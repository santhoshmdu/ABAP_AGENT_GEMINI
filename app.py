from flask import Flask, render_template, request, jsonify, session
import os
import google.generativeai as genai
from utils.mcp_client import MCPClient
from dotenv import load_dotenv
import json

load_dotenv()

app = Flask(__name__)
app.secret_key = os.urandom(24)

# Configuration
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
# Default to docker compose exec since user mentioned docker is running
MCP_COMMAND = os.getenv("MCP_COMMAND", "docker compose exec -T sap-mcp node dist/index.js") 

if not GEMINI_API_KEY:
    print("WARNING: GEMINI_API_KEY not found in environment variables.")

genai.configure(api_key=GEMINI_API_KEY)

# Initialize MCP Client
# Note: In a real production app, we'd need a better way to manage this process lifecycle.
# For a single-user local app, a global instance is acceptable.
mcp_client = MCPClient(MCP_COMMAND)

try:
    mcp_client.start()
except Exception as e:
    print(f"Failed to start MCP Client: {e}")

# Gemini Model Setup
generation_config = {
    "temperature": 0.7,
    "top_p": 1,
    "top_k": 1,
    "max_output_tokens": 8000,
}

safety_settings = [
    {
        "category": "HARM_CATEGORY_HARASSMENT",
        "threshold": "BLOCK_MEDIUM_AND_ABOVE"
    },
    {
        "category": "HARM_CATEGORY_HATE_SPEECH",
        "threshold": "BLOCK_MEDIUM_AND_ABOVE"
    },
    {
        "category": "HARM_CATEGORY_SEXUALLY_EXPLICIT",
        "threshold": "BLOCK_MEDIUM_AND_ABOVE"
    },
    {
        "category": "HARM_CATEGORY_DANGEROUS_CONTENT",
        "threshold": "BLOCK_MEDIUM_AND_ABOVE"
    },
]

model = genai.GenerativeModel(model_name="gemini-2.5-flash",
                              generation_config=generation_config,
                              safety_settings=safety_settings)

chat_sessions = {}

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/chat', methods=['POST'])
def chat():
    data = request.json
    user_message = data.get('message')
    session_id = session.get('session_id', os.urandom(8).hex())
    session['session_id'] = session_id

    if session_id not in chat_sessions:
        chat_sessions[session_id] = model.start_chat(history=[])
    
    chat_session = chat_sessions[session_id]
    
    # Execution Trace
    steps = []
    max_iterations = 25
    iteration = 0

    try:
        # Fetch available tools
        tools_list = []
        try:
            response = mcp_client.send_request("tools/list", timeout=5)
            if response and 'tools' in response:
                tools_list = response['tools']
        except Exception as e:
            print(f"Error fetching tools: {e}")

        # Construct System Prompt with Tools and Thought Instructions
        tool_definitions = ""
        for tool in tools_list:
            tool_definitions += f"- {tool['name']}: {tool.get('description', '')} Args: {json.dumps(tool.get('inputSchema', {}))}\n"
        
        # Add client-side tool definition
        tool_definitions += '- update_editor: Update the code editor content. Args: {"code": "SEE_ABOVE", "language": "string"}\n'
            
        system_instruction = f"""
You are a helpful assistant with access to these tools:
{tool_definitions}

**Instructions:**
1.  **Analyze the Request:** First, think about what needs to be done.
2.  **Formulate a Plan:** Break it down into steps if necessary.
3.  **Use Tools:** If you need information or need to perform an action, use the available tools.
4.  **Multi-Step:** You can use multiple tools in valid sequence. Wait for the result of one before deciding the next.
5.  **Code Editing (CRITICAL):** 
    *   **DO NOT** put the code inside the JSON arguments. It breaks easily.
    *   **INSTEAD**, write the code in a standard Markdown block (e.g., ```abap ... ```) in your response.
    *   **THEN**, immediately call `update_editor` with the argument `code="SEE_ABOVE"`.
    *   Example:
        ```abap
        REPORT z_my_report.
        ...
        ```
        <thought>I have written the code.</thought>
        {{ "tool": "update_editor", "args": {{ "code": "SEE_ABOVE", "language": "abap" }} }}

6.  **Iteration & Verification:** If a tool fails or gives unexpected results, try a different approach. Do not give up easily.
7.  **Feedback:** If a task is taking multiple steps, you can provide intermediate updates to the user by outputting a short text response (without a tool call) before continuing.
8.  **Autonomous Resolution:** Do not ask the user for information you can find yourself. For example, if you need an object type (PROG, CLAS, etc.) for a specific object, use the `search_object` tool to find it first.

**Response Format:**
You MUST use the following format for your inner monologue and tool usage:

<thought>
Explain your reasoning here. What are you looking for? What is the next step?
</thought>

To call a tool, output a JSON object ONLY:
{{ "tool": "tool_name", "args": {{ ... }} }}

If you have the final answer or don't need a tool, just respond normally (after the thought).
"""

        # We append the system instruction to the user message for context in this turn
        # In a real agent, this would be a system message in history, but here we just prepend it.
        # We only prepend it if it's the start of a request? 
        # Actually, for every "turn" in the loop, we might need to remind it or just rely on history.
        # Let's verify if 'chat_session' history is enough. 
        # We will inject it into the first message of this loop.
        
        current_prompt = f"{system_instruction}\nUser: {user_message}"
        
        while iteration < max_iterations:
            iteration += 1
            print(f"--- Iteration {iteration} ---")
            
            # Send message to Gemini
            gemini_response = chat_session.send_message(current_prompt)
            response_text = gemini_response.text
            print(f"Raw Response: {response_text[:100]}...")

            # Parse Response
            # 1. Extract Thoughts
            import re
            thought_match = re.search(r'<thought>(.*?)</thought>', response_text, re.DOTALL)
            thought_content = None
            if thought_match:
                thought_content = thought_match.group(1).strip()
                steps.append({"type": "thought", "content": thought_content})
            
            # 2. Check for Tool Call (JSON)
            tool_executed = False
            
            # Attempt to find JSON tool call
            potential_json = None
            tool_call = None
            
            # Look for JSON block
            json_match = re.search(r'\{.*\}', response_text, re.DOTALL)
            if json_match:
                try:
                    # Try to parse the JSON block found
                    candidate = json_match.group(0)
                    tool_call = json.loads(candidate)
                    potential_json = candidate
                except json.JSONDecodeError:
                    # If strictly valid JSON isn't found, try to find the start and repair end
                    start_match = re.search(r'\{\s*"tool"\s*:', response_text)
                    if start_match:
                         start_idx = start_match.start()
                         candidate = response_text[start_idx:]
                         # Try repairing common truncation
                         for repair in ['}', '"}', '"}}', '"} }']:
                             try:
                                 tool_call = json.loads(candidate + repair)
                                 potential_json = candidate + repair
                                 break
                             except:
                                 pass
            
            if potential_json and tool_call:
                if "tool" in tool_call and "args" in tool_call:
                    tool_name = tool_call["tool"]
                    tool_args = tool_call["args"]
                    
                    # Logic for "SEE_ABOVE" code extraction
                    if tool_name == 'update_editor' and tool_args.get('code') == 'SEE_ABOVE':
                        # Find the LAST code block in the response text
                        # Regex for python/abap/... code blocks
                        code_blocks = re.findall(r'```(?:\w+)?\n(.*?)```', response_text, re.DOTALL)
                        if code_blocks:
                            extracted_code = code_blocks[-1].strip()
                            tool_args['code'] = extracted_code
                            print("Extracted code from Markdown block.")
                        else:
                            # Fallback: maybe just look for a large block of text?
                            # Or maybe the code was truncated? 
                            # If truncated, the last block might not satisfy the regex (missing closing ```)
                            # Let's try to find a start ``` and take everything until the JSON start
                            last_code_start = response_text.rfind('```')
                            if last_code_start != -1:
                                # Start after ```python\n or just ```\n
                                # Find newline after start
                                newline_idx = response_text.find('\n', last_code_start)
                                if newline_idx != -1:
                                    # The code is from newline_idx + 1 up to the start of the JSON
                                    # Identify JSON start
                                    json_start = response_text.find('{', newline_idx)
                                    if json_start != -1:
                                        extracted_code = response_text[newline_idx+1 : json_start].strip()
                                        # Remove closing ``` if present
                                        if extracted_code.endswith('```'):
                                            extracted_code = extracted_code[:-3].strip()
                                        tool_args['code'] = extracted_code
                                        print("Extracted code from truncated block.")

                    steps.append({
                        "type": "tool_call", 
                        "name": tool_name, 
                        "args": tool_args
                    })
                    
                    print(f"Executing tool: {tool_name}")
                    
                    if tool_name == 'update_editor':
                        tool_result = {"status": "displayed_to_user"}
                        steps.append({
                            "type": "tool_result",
                            "result": tool_result
                        })
                        tool_executed = True
                    else:
                        try:
                            tool_result = mcp_client.call_tool(tool_name, tool_args)
                        except Exception as tool_err:
                            tool_result = {"error": str(tool_err)}

                        steps.append({
                            "type": "tool_result",
                            "result": tool_result
                        })
                        tool_executed = True
                    
                    current_prompt = f"Tool Output: {json.dumps(tool_result)}\n\nWhat is the next step? (Recall: <thought>...</thought> then JSON or Answer)"

            # Fallback for when JSON fails completely but update_editor was intended
            if not tool_executed and ('"tool": "update_editor"' in response_text or '"tool":"update_editor"' in response_text):
                 # Try to extract code regardless of JSON state if we see update_editor
                 code_blocks = re.findall(r'```(?:\w+)?\n(.*?)```', response_text, re.DOTALL)
                 if code_blocks:
                     extracted_code = code_blocks[-1].strip()
                     tool_name = "update_editor"
                     tool_args = {"code": extracted_code, "language": "python"} # Default
                     
                     steps.append({
                            "type": "tool_call", 
                            "name": tool_name, 
                            "args": tool_args
                     })
                     steps.append({
                            "type": "tool_result",
                            "result": {"status": "displayed_to_user (fallback extraction)"}
                     })
                     tool_executed = True
                     current_prompt = "Tool Output: {\"status\": \"displayed_to_user\"}\n\nNext?"
            
            # AGGRESSIVE FALLBACK: If we still haven't executed a tool, but there is a code block,
            # and it looks like a file (not just a one-liner), assume it's meant for the editor.
            if not tool_executed:
                # 1. Try standard regex with more leniency (\s+ instead of \n)
                code_blocks = re.findall(r'```(?:\w+)?\s+(.*?)```', response_text, re.DOTALL)
                
                extracted_code = None
                language = "python" # Default

                if code_blocks:
                    # Take the largest block? Or the last one?
                    last_block = code_blocks[-1].strip()
                    if len(last_block) > 50:
                        extracted_code = last_block
                        # Try to detect language
                        lang_match = re.search(r'```(\w+)', response_text)
                        language = lang_match.group(1) if lang_match else "python"
                
                # 2. If no valid block found, check for TRUNCATED block (unclosed)
                if not extracted_code:
                    last_code_start = response_text.rfind('```')
                    if last_code_start != -1:
                        # Check if closed
                        # If finding ``` after start fails
                        if response_text.find('```', last_code_start + 3) == -1:
                            # It's an unclosed block!
                            # Find newline after start
                            newline_idx = response_text.find('\n', last_code_start)
                            start_content = newline_idx + 1 if newline_idx != -1 else last_code_start + 3
                            
                            truncated_content = response_text[start_content:].strip()
                            if len(truncated_content) > 50:
                                extracted_code = truncated_content
                                # Try language
                                lang_line = response_text[last_code_start+3 : newline_idx].strip()
                                language = lang_line if lang_line else "python"
                                print("Detected TRUNCATED code block.")

                if extracted_code:
                     print("Aggressive fallback: Found code block, sending to editor.")
                     tool_name = "update_editor"
                     tool_args = {"code": extracted_code, "language": language}
                        
                     steps.append({
                            "type": "tool_call", 
                            "name": tool_name, 
                            "args": tool_args
                     })
                     steps.append({
                            "type": "tool_result",
                            "result": {"status": "displayed_to_user (aggressive fallback)"}
                     })
                     tool_executed = True
                     current_prompt = "Tool Output: {\"status\": \"displayed_to_user\"}\n\nNext?"

            
            if not tool_executed:
                # If no tool was executed, and we have a thought, the rest is the final answer.
                # Or if no thought and no tool, it's just an answer.
                
                # Clean up the response text for display (remove thought tags)
                clean_response = re.sub(r'<thought>.*?</thought>', '', response_text, flags=re.DOTALL).strip()
                
                if clean_response:
                    steps.append({"type": "answer", "content": clean_response})
                    break # Final answer reached
                elif thought_content and not json_match:
                     # Only thought, no answer? Ask to continue.
                     current_prompt = "Please continue."
                else:
                    # Fallback
                    steps.append({"type": "answer", "content": response_text})
                    break

        return jsonify({"steps": steps})

    except Exception as e:
        print(f"Error in chat loop: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/api/feedback', methods=['POST'])
def feedback():
    data = request.json
    # Log feedback
    with open('feedback.log', 'a') as f:
        f.write(json.dumps(data) + "\n")
    return jsonify({"status": "success"})

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)

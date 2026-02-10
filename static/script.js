// DOM Elements
const chatContainer = document.getElementById('chat-container');
const userInput = document.getElementById('user-input');
const sendBtn = document.getElementById('send-btn');
const contextContent = document.getElementById('context-content');
const contextPanel = document.querySelector('.context-panel');

// Markdown configuration
marked.setOptions({
    highlight: function(code, lang) {
        return code; // Syntax highlighting could be added here
    },
    breaks: true
});

function addMessage(text, sender) {
    const msgDiv = document.createElement('div');
    msgDiv.classList.add('message', sender);
    
    if (sender === 'assistant') {
        const contentDiv = document.createElement('div');
        contentDiv.className = 'content';
        contentDiv.innerHTML = marked.parse(text);
        msgDiv.appendChild(contentDiv);
        
        // Add feedback buttons
        const feedbackDiv = document.createElement('div');
        feedbackDiv.className = 'feedback-actions';
        feedbackDiv.innerHTML = `
            <button class="feedback-btn" onclick="sendFeedback('up', this)">👍</button>
            <button class="feedback-btn" onclick="sendFeedback('down', this)">👎</button>
        `;
        msgDiv.appendChild(feedbackDiv);
    } else {
        msgDiv.textContent = text;
    }
    
    chatContainer.appendChild(msgDiv);
    scrollToBottom();
}

function scrollToBottom() {
    chatContainer.scrollTop = chatContainer.scrollHeight;
}

function addLog(text) {
    const entry = document.createElement('div');
    entry.className = 'log-entry';
    entry.textContent = `[${new Date().toLocaleTimeString()}] ${text}`;
    contextContent.appendChild(entry);
    // Auto-scroll logs
    contextContent.scrollTop = contextContent.scrollHeight;
}


// Editor Global Variable
// Editor Global Variable
let editor;
let pendingEditorCode = null; // Store code if editor loads late

require.config({ paths: { 'vs': 'https://cdnjs.cloudflare.com/ajax/libs/monaco-editor/0.45.0/min/vs' }});

require(['vs/editor/editor.main'], function() {
    editor = monaco.editor.create(document.getElementById('monaco-editor-container'), {
        value: '// Code will appear here...',
        language: 'python', // Default
        theme: 'vs', // Light theme
        readOnly: false,
        automaticLayout: true
    });
    
    // Check for pending code
    if (pendingEditorCode) {
        editor.setValue(pendingEditorCode.code);
        if (pendingEditorCode.language) {
            monaco.editor.setModelLanguage(editor.getModel(), pendingEditorCode.language);
        }
        pendingEditorCode = null;
    }
    
    // Log user changes
    editor.onDidChangeModelContent((e) => {
        if (!e.isFlush) { 
             // User typing
        }
    });
});

function updateEditorContent(code, language) {
    if (editor) {
        const model = editor.getModel();
        monaco.editor.setModelLanguage(model, language || 'python');
        editor.setValue(code);
    } else {
        // Queue it up
        pendingEditorCode = { code: code, language: language || 'python' };
        console.log('Editor not ready, queuing update');
    }
}

function renderStep(step, targetDiv) {
    if (step.type === 'thought') {
        const thoughtDiv = document.createElement('div');
        thoughtDiv.className = 'thought-container';
        thoughtDiv.innerHTML = `
            <div class="thought-process">
                <div class="thought-summary" onclick="this.nextElementSibling.style.display = this.nextElementSibling.style.display === 'none' ? 'block' : 'none'">
                    <span>💭 Thought Process</span>
                </div>
                <div class="thought-content" style="display: none;">${marked.parse(step.content)}</div>
            </div>
        `;
        targetDiv.appendChild(thoughtDiv);
        return thoughtDiv; 
    } else if (step.type === 'tool_call') {
        addLog(`🛠️ Tool Call: ${step.name}`);
        addLog(`Args: ${JSON.stringify(step.args)}`);
    } else if (step.type === 'tool_result') {
        if (step.result && step.result.status === 'displayed_to_user') {
            // This was an editor update
            // We need to find the tool call args to get the code?
            // The result doesn't have the code.
            // But we executed it locally? Wait, the backend executed it symbolically.
            // Actually, we need to handle the execution HERE based on the tool call step.
            // But the 'tool_call' step happened before.
            // We should check the previous step or just rely on the tool call itself?
            // THE PROBLEM: The backend isn't sending the code in the 'result'.
            // AND we process steps sequentially.
            // When we see 'tool_call' for 'update_editor', we should execute it.
            // Let's modify the 'tool_call' handler below using a check.
        } else {
            addLog(`✅ Result: ${JSON.stringify(step.result)}`);
        }
    } else if (step.type === 'answer') {
        const contentDiv = document.createElement('div');
        contentDiv.innerHTML = marked.parse(step.content);
        targetDiv.appendChild(contentDiv);
        
        const feedbackDiv = document.createElement('div');
        feedbackDiv.className = 'feedback-actions';
        feedbackDiv.innerHTML = `
            <button class="feedback-btn" onclick="sendFeedback('up', this)">👍</button>
            <button class="feedback-btn" onclick="sendFeedback('down', this)">👎</button>
        `;
        targetDiv.appendChild(feedbackDiv);
    }
    
    // Check if this step was an editor update tool call
    if (step.type === 'tool_call' && step.name === 'update_editor') {
        if (step.args && step.args.code) {
             updateEditorContent(step.args.code, step.args.language);
             addLog(`📝 Editor updated with ${step.args.language || 'code'}`);
        }
    }
}

async function sendMessage() {
    const text = userInput.value.trim();
    if (!text) return;
    
    // Clear input
    userInput.value = '';
    
    // Add user message
    addMessage(text, 'user');
    
    // Create a container for the assistant's response sequence
    const assistantMsgContainer = document.createElement('div');
    assistantMsgContainer.classList.add('message', 'assistant');
    chatContainer.appendChild(assistantMsgContainer);
    scrollToBottom();
    
    // Show initial loading/thinking
    const thinkingIndicator = document.createElement('div');
    thinkingIndicator.className = 'thinking-active';
    thinkingIndicator.textContent = 'Thinking...';
    assistantMsgContainer.appendChild(thinkingIndicator);
    
    try {
        const response = await fetch('/api/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message: text })
        });
        
        const data = await response.json();
        
        // Remove generic thinking indicator
        thinkingIndicator.remove();
        
        if (data.error) {
            assistantMsgContainer.innerHTML = `<div style="color:red">Error: ${data.error}</div>`;
            addLog(`Error: ${data.error}`);
            return;
        }

        // Process steps sequentially with visual effect
        if (data.steps) {
            for (const step of data.steps) {
                if (step.type === 'thought') {
                    // Show as faded text first
                    const tempThought = document.createElement('div');
                    tempThought.className = 'thinking-active';
                    tempThought.textContent = step.content;
                    assistantMsgContainer.appendChild(tempThought);
                    scrollToBottom();
                    
                    // Simulate reading/processing time (optional, maybe 500ms)
                    await new Promise(r => setTimeout(r, 800));
                    
                    // Remove temp text and add folded version
                    tempThought.remove();
                    renderStep(step, assistantMsgContainer);
                } else {
                    renderStep(step, assistantMsgContainer);
                }
                scrollToBottom();
            }
        } else if (data.response) {
            // Fallback for simple response
            assistantMsgContainer.innerHTML = `<div class="content">${marked.parse(data.response)}</div>`;
        }
        
    } catch (e) {
        if (thinkingIndicator) thinkingIndicator.remove();
        assistantMsgContainer.innerHTML = `<div style="color:red">Network Error: ${e.message}</div>`;
        addLog(`Network Error: ${e.message}`);
    }
}

// Feedback
window.sendFeedback = async function(type, btn) {
    // Visual feedback
    const parent = btn.parentElement;
    parent.innerHTML = type === 'up' ? '<span style="color:#4CAF50">Thanks!</span>' : '<span style="color:#f44336">Noted.</span>';
    
    // Send to backend
    // Context is tricky here without IDs, but we can send "last message" implicitly or just the type
    await fetch('/api/feedback', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ type: type, timestamp: Date.now() })
    });
}

// Toggle Context
window.toggleContext = function() {
    contextContent.classList.toggle('open');
    const icon = document.querySelector('.toggle-icon');
    icon.textContent = contextContent.classList.contains('open') ? '▲' : '▼';
}

// Auto-resize textarea
userInput.addEventListener('input', function() {
    this.style.height = 'auto'; // Reset height
    this.style.height = (this.scrollHeight) + 'px'; // Set to scrollHeight
    if (this.value === '') {
        this.style.height = 'auto'; // Reset if empty
    }
});

// Event Listeners
sendBtn.addEventListener('click', () => {
    sendMessage();
    // Reset height after sending
    userInput.style.height = 'auto';
});

userInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
        // Reset height after sending
        userInput.style.height = 'auto';
    }
});

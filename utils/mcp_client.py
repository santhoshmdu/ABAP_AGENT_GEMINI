import subprocess
import json
import threading
import time
import os
import sys

class MCPClient:
    def __init__(self, command):
        self.command = command
        self.process = None
        self.request_id = 0
        self.pending_requests = {}
        self.lock = threading.Lock()
        self.running = False

    def start(self):
        """Starts the MCP server process."""
        try:
            # shell=True required for complex commands on Windows sometimes, but dangerous
            # best to split command if possible.
            # However, for 'docker run ...', splitting is fine.
            if isinstance(self.command, str):
                cmd_args = self.command.split()
            else:
                cmd_args = self.command

            self.process = subprocess.Popen(
                cmd_args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1  # Line buffered
            )
            self.running = True
            
            # Start a thread to read stdout
            self.reader_thread = threading.Thread(target=self._read_loop, daemon=True)
            self.reader_thread.start()
            
            # Start a thread to read stderr (logging)
            self.error_thread = threading.Thread(target=self._error_loop, daemon=True)
            self.error_thread.start()
            
            print(f"MCP Client started with command: {self.command}")
            
            # Initialize connection? Usually MCP requires an 'initialize' request
            # But specific servers might just start. We'll assume standard MCP.
            # Actually, standard MCP requires 'initialize'. We'll implement that if needed.
            # For now, let's just try to list tools.
            # Wait a bit for startup
            time.sleep(2)
            
            return True
        except Exception as e:
            print(f"Failed to start MCP Client: {e}")
            return False

    def stop(self):
        """Stops the MCP server process."""
        self.running = False
        if self.process:
            self.process.terminate()
            self.process = None

    def _read_loop(self):
        """Reads JSON-RPC messages from stdout."""
        while self.running and self.process:
            try:
                line = self.process.stdout.readline()
                if not line:
                    break
                
                line = line.strip()
                if not line:
                    continue
                    
                # Try to parse JSON
                try:
                    message = json.loads(line)
                    self._handle_message(message)
                except json.JSONDecodeError:
                    print(f"MCP STDOUT (non-JSON): {line}")
            except Exception as e:
                print(f"Error reading from MCP: {e}")
                break

    def _error_loop(self):
        """Reads stderr."""
        while self.running and self.process:
            try:
                line = self.process.stderr.readline()
                if not line:
                    break
                print(f"MCP STDERR: {line.strip()}", file=sys.stderr)
            except:
                break

    def _handle_message(self, message):
        """Handles an incoming JSON-RPC message."""
        if 'id' in message:
            request_id = message['id']
            with self.lock:
                if request_id in self.pending_requests:
                    # Resolve the pending request
                    future = self.pending_requests.pop(request_id)
                    future['result'] = message
                    future['event'].set()
        elif 'method' in message:
            # Notification or request from server
            # For now log it
            print(f"MCP Notification: {message['method']}")

    def send_request(self, method, params=None, timeout=60):
        """Sends a JSON-RPC request and waits for a response."""
        if not self.process:
            raise Exception("MCP Client not started")

        self.request_id += 1
        current_id = self.request_id
        
        request = {
            "jsonrpc": "2.0",
            "method": method,
            "id": current_id
        }
        if params is not None:
            request["params"] = params

        # Setup future
        event = threading.Event()
        response_container = {'result': None, 'event': event}
        
        with self.lock:
            self.pending_requests[current_id] = response_container
        
        # specific to 'initialize'
        if method == "initialize":
            request["params"] = {
                "protocolVersion": "2024-11-05", 
                "capabilities": {}, 
                "clientInfo": {"name": "flask-mcp-client", "version": "1.0.0"}
            }

        try:
            json_str = json.dumps(request)
            print(f"Sending: {json_str}")
            self.process.stdin.write(json_str + "\n")
            self.process.stdin.flush()
        except Exception as e:
            with self.lock:
                if current_id in self.pending_requests:
                    del self.pending_requests[current_id]
            raise e

        # Wait for response
        if event.wait(timeout):
            response = response_container['result']
            if 'error' in response:
                raise Exception(f"MCP Error: {response['error']}")
            return response.get('result')
        else:
            with self.lock:
                if current_id in self.pending_requests:
                    del self.pending_requests[current_id]
            raise TimeoutError(f"Request {method} timed out")

    def list_tools(self):
        """Lists available tools."""
        # Ensure initialized
        # We might need to handle initialization state properly.
        # But let's try calling tools/list.
        return self.send_request("tools/list")

    def call_tool(self, name, arguments, timeout=600):
        """Calls a specific tool."""
        return self.send_request("tools/call", {
            "name": name,
            "arguments": arguments
        }, timeout=timeout)

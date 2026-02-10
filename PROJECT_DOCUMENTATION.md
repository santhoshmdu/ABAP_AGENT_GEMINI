# Intelligent SAP ABAP Agent - Current Implementation Documentation

## 1. Project Overview

The **Intelligent SAP ABAP Agent** is a Flask-based web application that interfaces with an SAP S/4HANA system using the **Model Context Protocol (MCP)**. It uses **Google Gemini 1.5 Flash** as the reasoning engine to interpret user requests and execute SAP tools.

**Current Capabilities:**

- **Web Interface**: A chat-based UI for interacting with the agent.
- **AI Reasoning**: Powered by Google Gemini (`gemini-2.5-flash`).
- **SAP Integration**: Direct execution of ABAP tools (Syntax Check, Object Search, Read Source) via a local Node.js subprocess.
- **Deployment Ready**: Dockerized with a custom entrypoint for AWS Fargate execution.

---

## 2. System Architecture (Current Code)

The application follows a monolithic container pattern where the Python web server and the Node.js MCP server run in the same environment.

### 2.1. Component Diagram

```mermaid
graph LR
    subgraph "Application Container"
        style "Application Container" fill:#f0faff,stroke:#0073bb

        Flask["Flask App (app.py)"]
        gemini_lib["google-generativeai Lib"]
        mcp_utils["utils/mcp_client.py"]

        subgraph "Subprocess (Node.js)"
            NodeMCP["MCP Server (dist/index.js)"]
        end

        Flask --> gemini_lib
        Flask --> mcp_utils
        mcp_utils <-->|"StdIO (JSON-RPC)"| NodeMCP
    end

    subgraph "External Services"
        GeminiCloud["Google Gemini API"]
        SAP["SAP S/4HANA System"]
    end

    gemini_lib <-->|"HTTPS (API Key)"| GeminiCloud
    NodeMCP <-->|"RFC / OData"| SAP
```

### 2.2. Request Processing Flow

When a user sends a message, the following sequence occurs within `app.py`:

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Flask as Flask Routes
    participant Session as Chat Session
    participant Gemini as Google Gemini API
    participant MCP as MCPClient Class
    participant Node as Node.js Process

    User->>Flask: POST /api/chat
    Flask->>Session: Retrieve/Create Session

    rect rgb(240, 248, 255)
        Note right of Flask: Agent Loop (Reasoning)
        Flask->>MCP: list_tools()
        MCP->>Node: {"method": "tools/list"}
        Node-->>MCP: [Tools List]
        MCP-->>Flask: Returns Tools

        Flask->>Gemini: Send User Prompt + Tool Definitions
        Gemini-->>Flask: Response (Thought + Tool Call?)

        alt Gemini decides to call a tool
            Flask->>MCP: call_tool(name, args)
            MCP->>Node: {"method": "tools/call", ...}
            Node-->>MCP: Tool Result
            MCP-->>Flask: Result JSON

            Flask->>Gemini: Send Tool Result
            Gemini-->>Flask: Final Natural Language Answer
        end
    end

    Flask-->>User: JSON Response
```

---

## 3. Codebase Structure

### A. Core Application (`app.py`)

- **Framework**: Flask.
- **AI Model**: `gemini-2.5-flash`.
- **Configuration**:
  - `GEMINI_API_KEY`: Loaded from environment.
  - `MCP_COMMAND`: Defaults to `node dist/index.js` (controlled by Dockerfile/Env).
- **Tool Handling**: Dynamically fetches tools from the MCP server at the start of each chat turn to ensure the LLM knows exactly what it can do.

### B. MCP Client (`utils/mcp_client.py`)

- **Process Management**: Uses `subprocess.Popen` to start the Node.js MCP server.
- **Communication**: detailed implementation of JSON-RPC 2.0 over `stdin`/`stdout`.
- **Threading**: Implements separate reader threads to handle the non-blocking output from the Node.js process.

### C. Docker Configuration (`Dockerfile`)

- **Base Image**: `abap-accelerator-q:3.2.1-node22` (The MCP Server).
- **Layering**: Installs Python 3 and Flask on top of the Node.js base.
- **Entrypoint**: `entrypoint.sh` handles the generation of secrets (for AWS compatibility) before starting the app.

---

## 4. Current AWS Deployment Configuration

The code is configured to run on **AWS Fargate** using the following specific AWS integration points utilized in the `Dockerfile` and `entrypoint.sh`.

### 4.1. Infrastructure mapping

| Component             | Implementation Detail                     | AWS Service                   |
| :-------------------- | :---------------------------------------- | :---------------------------- |
| **Container Runtime** | `Dockerfile` combines Python + Node.      | **AWS Fargate**               |
| **Secret Injection**  | `entrypoint.sh` writes env vars to files. | **AWS Secrets Manager**       |
| **Traffic Ingress**   | `app.py` binds to `0.0.0.0:5000`.         | **Application Load Balancer** |
| **Image Storage**     | `docker build` tags.                      | **Amazon ECR**                |
| **Logging**           | `stdout` from Flask/Node.                 | **CloudWatch Logs**           |

### 4.2. Deployment Diagram

```mermaid
graph TD
    User(("User"))

    subgraph AWS_VPC ["AWS VPC"]
        ALB["ALB (Load Balancer)"]

        subgraph Fargate ["Fargate Task"]
            Container["Docker Container"]

            subgraph Processes
                Proc1["python app.py"]
                Proc2["node dist/index.js"]
            end
        end

        Secrets["AWS Secrets Manager"]
        Logs["CloudWatch"]
    end

    User --> ALB
    ALB --> Container
    Container --> Proc1
    Proc1 <--> Proc2

    Proc1 -.->|"Read Secrets"| Secrets
    Proc1 -.->|"Write Logs"| Logs
```

## 5. Required IAM Permissions (For Current Code)

Since the code uses `entrypoint.sh` to potentially read secrets and the Docker container runs in ECS, the following strict permissions are required for the **ECS Execution Role**:

1.  **`secretsmanager:GetSecretValue`**: To allow the container environment to be populated with `SAP_PASSWORD` and `GEMINI_API_KEY`.
2.  **`kms:Decrypt`**: If the secrets are encrypted with a custom key.
3.  **`logs:CreateLogStream`** / **`logs:PutLogEvents`**: For standard output logging.

No _Task Role_ permissions are currently needed for Bedrock or S3, as the code exclusively uses the Gemini API (external via internet) and local filesystem.

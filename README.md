# Intelligent SAP ABAP Agent with MCP

**Date:** 10/02/2026

This project implements an AI-driven agent capable of interacting with SAP S/4HANA systems using the **Model Context Protocol (MCP)**. It leverages the **ABAP Accelerator for Amazon Q Developer** as an MCP server to perform comprehensive ABAP development tasks.

## ⚠️ Important Notes & Constraints

1.  **SDK Version**: The current MCP implementation uses AWS SDK for JavaScript v2, which is in maintenance mode. Future updates should target migration to AWS SDK v3.
2.  **AI Integration**: While designed for Amazon Q Developer (a paid service at ~$19/user/month), this MCP server is standard-compliant and can be connected to **any AI agent** or AI Core (e.g., Antigravity, Cursor, Claude Desktop).
3.  **Network Requirement**: The SAP Host (`s4h2024.infrabeat.com:44302`) must be reachable via HTTP (Web or Remote) for the MCP server to function.

---

## 🏗️ Architecture Overview

The core component is the **ABAP Accelerator MCP Server**, which helps organizations create, test, document, and transform SAP ABAP code faster and with higher accuracy.

Reference: `aws-solutions-library-samples/guidance-for-deploying-sap-abap-accelerator-for-amazon-q-developer`

### Available ABAP Tools

Once configured, your AI agent can invoke these tools:

#### Object Management

| Tool                        | Description                                       |
| :-------------------------- | :------------------------------------------------ |
| `aws_abap_cb_get_objects`   | List ABAP objects in a package or namespace       |
| `aws_abap_cb_create_object` | Create new ABAP objects (classes, programs, etc.) |
| `aws_abap_cb_get_source`    | Retrieve source code of an ABAP object            |
| `aws_abap_cb_update_source` | Update source code of an existing object          |
| `aws_abap_cb_search_object` | Search for ABAP objects by name or pattern        |

#### Development & Testing

| Tool                          | Description                  |
| :---------------------------- | :--------------------------- |
| `aws_abap_cb_check_syntax`    | Validate ABAP syntax         |
| `aws_abap_cb_activate_object` | Activate ABAP objects        |
| `aws_abap_cb_run_unit_tests`  | Execute ABAP unit tests      |
| `aws_abap_cb_run_atc_check`   | Run ABAP Test Cockpit checks |

#### Advanced Operations

| Tool                                      | Description                             |
| :---------------------------------------- | :-------------------------------------- |
| `aws_abap_cb_generate_documentation`      | Generate technical documentation        |
| `aws_abap_cb_get_migration_analysis`      | Analyze code for S/4HANA migration      |
| `aws_abap_cb_create_or_update_test_class` | Create or update ABAP unit test classes |

---

## 🚀 Setup Guide (Windows)

### Step 1: Install Docker

Download and install Docker Desktop from [docs.docker.com/desktop](https://docs.docker.com/desktop).
Verify installation:

```powershell
docker --version
```

### Step 2: Download ABAP Accelerator MCP Server

Download the container image tarball:

```powershell
wget https://media.githubusercontent.com/media/aws-solutions-library-samples/guidance-for-deploying-sap-abap-accelerator-for-amazon-q-developer/main/assets/abap-accelerator-q-3.2.1-node22.tar
```

### Step 3: Load the Container Image

Navigate to your download folder and load the image into Docker:

```powershell
# Navigate to download location
cd C:\path\to\download\folder

# Load image
docker load -i abap-accelerator-q-3.2.1-node22.tar
```

Verify the image is loaded:

```powershell
docker images | findstr abap-accelerator-q
# Expected Output: abap-accelerator-q   3.2.1-node22   ...
```

### Step 4: Create Secrets File

**Security Warning**: Never store passwords in config files or environment variables.

1.  Create a secrets directory:
    ```powershell
    mkdir C:\Users\Santhosh T\Desktop\aws_abap_test\secrets
    ```
2.  Create the password file (ensure no extra newlines/spaces):
    ```powershell
    echo your-sap-password> "C:\Users\Santhosh T\Desktop\aws_abap_test\secrets\sap_password"
    ```

### Step 5: Run & Test the Container

**Option A: Docker CLI**

```powershell
docker run --rm -i --platform linux/amd64 ^
  --mount type=bind,source="C:/Users/Santhosh T/Desktop/aws_abap_test/secrets",target=/run/secrets,readonly ^
  -e SAP_HOST=Company.com:44302 ^
  -e SAP_CLIENT=100 ^
  -e SAP_USERNAME=USERNAME ^
  -e SAP_LANGUAGE=EN ^
  -e SAP_SECURE=true ^
  abap-accelerator-q:3.2.1-node22 ^
  node dist/index.js
```

**Option B: Docker Compose (Recommended)**
Create a `docker-compose.yml` file:

```yaml
services:
  sap-mcp:
    image: abap-accelerator-q:3.2.1-node22
    platform: linux/amd64
    environment:
      SAP_HOST: Company.com
      SAP_CLIENT: 100
      SAP_USERNAME: USERNAME
      SAP_LANGUAGE: EN
      SAP_SECURE: "true"
      SAP_INSTANCE: "00"
    volumes:
      - ./secrets:/run/secrets:ro
    command: node dist/index.js
```

Run with: `docker compose up`

_Success Indicator: Container starts without errors and waits for input._

---

## 🔌 Configure MCP for Antigravity (or VS Code)

Since native AWS integration is paid, we configure the MCP manually for your local agent.

### 1. Create the `wrapper.js`

The `wrapper.js` script is **essential**. It filters the output from the MCP server to ensure only valid JSON-RPC messages are sent to the AI agent, redirecting logs to `stderr`.

Create `C:\Users\path\aws_abap_test\secrets\wrapper.js`:

```javascript
const { spawn } = require("child_process");
const readline = require("readline");

// Spawn the original application
const child = spawn("node", ["dist/index.js"], {
  stdio: ["inherit", "pipe", "inherit"], // Inherit stdin/stderr, pipe stdout
});

const rl = readline.createInterface({
  input: child.stdout,
  terminal: false,
});

rl.on("line", (line) => {
  try {
    const trimmed = line.trim();
    // Check if the line looks like a JSON object (MCP message)
    if (trimmed.startsWith("{")) {
      // Pass through to stdout
      console.log(line);
    } else {
      // Redirect logs/garbage to stderr
      console.error(`[REDIRECTED] ${line}`);
    }
  } catch (e) {
    console.error(`Error processing line: ${e}`);
  }
});

child.on("exit", (code) => {
  process.exit(code);
});

child.on("error", (err) => {
  console.error(`Failed to start child process: ${err}`);
  process.exit(1);
});
```

### 2. Configure `mcp_config.json` (Antigravity/VS Code)

In Antigravity, open the **MCP Server Configuration** (Ctrl+Shift+P -> "MCP: Configure Server") and add the following entry.

**Note**: Ensure access to Docker is enabled and the `secrets` path is correct.

```json
{
  "mcpServers": {
    "abap-accelerator-q": {
      "command": "docker",
      "args": [
        "run",
        "--rm",
        "-i",
        "--platform",
        "linux/amd64",
        "--mount",
        "type=bind,source=C:/Users/full path/aws_abap_test/secrets,target=/run/secrets,readonly",
        "-e",
        "SAP_HOST=Comapny.com",
        "-e",
        "SAP_CLIENT=100",
        "-e",
        "SAP_USERNAME=USERNAME",
        "-e",
        "SAP_LANGUAGE=EN",
        "-e",
        "SAP_SECURE=true",
        "-e",
        "AWS_SDK_JS_SUPPRESS_MAINTENANCE_MODE_MESSAGE=1",
        "abap-accelerator-q:3.2.1-node22",
        "node",
        "/run/secrets/wrapper.js"
      ],
      "disabled": false
    }
  }
}
```

### 3. Usage

1.  Restart Antigravity/VS Code.
2.  The MCP tools will be listed in the environment config.
3.  You can now ask the agent to "List ABAP objects" or "Check syntax of ZPROGRAM".

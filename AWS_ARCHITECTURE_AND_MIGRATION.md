# End-to-End AWS Migration & Architecture Guide

## 1. Executive Summary

This document outlines the comprehensive architecture and migration plan for hosting the **SAP ABAP Agent** (Flask Application + MCP Server) on **AWS**. The solution leverages serverless containers (Fargate) for scalability, Secrets Manager for security, and Amazon Bedrock for generative AI capabilities.

## 2. System Architecture

The following diagram illustrates the high-level architecture of the deployed application.

```mermaid
graph TB
    subgraph Client_Layer ["Client Layer"]
        User(("User via Browser"))
    end

    subgraph AWS_Cloud ["AWS Cloud (VPC)"]
        style AWS_Cloud fill:#f9f9f9,stroke:#232f3e,stroke-width:2px

        ALB["Application Load Balancer (ALB)"]

        subgraph Public_Subnet ["Public Subnet"]
            NAT["NAT Gateway"]
        end

        subgraph Private_Subnet ["Private Subnet (App Layer)"]
            subgraph ECS_Cluster ["Amazon ECS Cluster"]
                subgraph Fargate_Task ["Fargate Task (Single Container)"]
                    style Fargate_Task fill:#e6f3ff,stroke:#0073bb
                    Flask["Flask App (Python)"]
                    MCP["MCP Server (Node.js)"]
                    Flask <-->|"StdIO / IPC"| MCP
                end
            end
        end

        Secrets["AWS Secrets Manager"]
        CloudWatch["Amazon CloudWatch Logs"]
        ECR["Amazon ECR (Image Registry)"]
        Bedrock["Amazon Bedrock (GenAI)"]
    end

    subgraph On_Premise ["Corporate Network / SAP"]
        SAP_System[("SAP S/4HANA System")]
    end

    %% Flows
    User -->|"HTTPS (443)"| ALB
    ALB -->|"HTTP (5000)"| Flask

    Flask -- "Retrieve Secrets" --> Secrets
    Flask -- "Log Output" --> CloudWatch

    %% AI Integration
    Flask -- "Invoke Model" --> Bedrock

    %% SAP Connectivity
    MCP -- "RFC / OData (via NAT)" --> SAP_System

    %% Deployment
    ECR -. "Pull Image" .-> Fargate_Task
```

### Component Breakdown

- **Application Load Balancer (ALB)**: The entry point for all user traffic. It handles SSL termination and routes traffic to the healthy Fargate tasks.
- **Amazon ECS (Fargate)**: Risks the application container. We use a **Sidecar-like pattern within a single container** (threading) or a proper sidecar in the task definition to run Flask and the MCP server together. _Note: Our extensive Dockerfile combines them into one image for simplicity._
- **AWS Secrets Manager**: Securely stores the `SAP_PASSWORD` and `GEMINI_API_KEY` (or Bedrock credentials). The application retrieves these at runtime.
- **Amazon Bedrock**: The target service for Generative AI, replacing the direct Gemini API call if desired for a full AWS-native implementation.
- **SAP S/4HANA**: The external system. The MCP server connects to it securely.

---

## 3. Request Flow (Sequence Diagram)

This diagram details the sequence of events when a user interacts with the agent.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant ALB as AWS ALB
    participant Flask as Flask App
    participant Secrets as Secrets Manager
    participant MCP as MCP Client (Python)
    participant MCPServer as MCP Server (Node.js)
    participant SAP as SAP System
    participant AI as Amazon Bedrock

    Note over Flask, Secrets: Startup / Init
    Flask->>Secrets: Get SAP_PASSWORD & API Keys
    Secrets-->>Flask: Returns Credentials
    Flask->>MCPServer: Start Subprocess (stdio)

    Note over User, AI: Runtime Interaction
    User->>ALB: Send Chat Message "Check System Status"
    ALB->>Flask: Forward Request

    Flask->>AI: Send Prompt + Tool Definitions
    AI-->>Flask: "Call Tool: get_system_status"

    Flask->>MCP: Call Tool "get_system_status"
    MCP->>MCPServer: JSON-RPC Request
    MCPServer->>SAP: RFC Call / OData Request
    SAP-->>MCPServer: System Health Data
    MCPServer-->>MCP: JSON-RPC Response
    MCP-->>Flask: Tool Result

    Flask->>AI: Send Tool Result
    AI-->>Flask: "The system is healthy..."

    Flask-->>ALB: HTTP Response
    ALB-->>User: Display Answer
```

---

## 4. CI/CD Pipeline Architecture

To automate the deployment of updates, we use AWS CodePipeline.

```mermaid
graph LR
    subgraph Source_Stage ["Source"]
        Repo[("AWS CodeCommit / GitHub")]
    end

    subgraph Build_Stage ["Build (AWS CodeBuild)"]
        Build["Docker Build"]
        Test["Unit Tests"]
        Push["Push to ECR"]
    end

    subgraph Deploy_Stage ["Deploy (AWS CodeDeploy / ECS)"]
        Update["Update ECS Service"]
        Rollout["Rolling Deployment"]
    end

    Repo -->|"Trigger"| Build
    Build --> Test
    Test --> Push
    Push --> Update
    Update --> Rollout
```

---

## 5. Implementation Guide

### Phase 1: Dockerization (Completed)

We have created a `Dockerfile` that bundles Python (Flask) and Node.js (MCP) into a single image.

- **Action**: Build and push this image to **Amazon ECR**.
  ```bash
  aws ecr get-login-password | docker login --username AWS --password-stdin <account_id>.dkr.ecr.us-east-1.amazonaws.com
  docker build -t abap-agent .
  docker tag abap-agent:latest <account_id>.dkr.ecr.us-east-1.amazonaws.com/abap-agent:latest
  docker push <account_id>.dkr.ecr.us-east-1.amazonaws.com/abap-agent:latest
  ```

### Phase 2: Infrastructure Setup

1.  **VPC**: Create a VPC with at least 2 public subnets (for ALB) and 2 private subnets (for Fargate).
2.  **Security Groups**:
    - _ALB SG_: Allow Inbound HTTPS (443) from `0.0.0.0/0`.
    - _ECS Task SG_: Allow Inbound TCP (5000) **only** from _ALB SG_.
3.  **Secrets**: Go to AWS Secrets Manager and create secrets for `SAP_PASSWORD` and `GEMINI_API_KEY`.

### Phase 3: IAM Roles

Create the **Execution Role** (for ECS to pull images and read secrets) and **Task Role** (for the app to call Bedrock/S3).

- **Execution Role Policy**:
  ```json
  {
    "Effect": "Allow",
    "Action": ["secretsmanager:GetSecretValue", "kms:Decrypt"],
    "Resource": ["arn:aws:secretsmanager:*:*:secret:SAP_PASSWORD-*"]
  }
  ```

### Phase 4: Deployment

1.  Create an **ECS Cluster** (Fargate).
2.  Create a **Task Definition**:
    - Image: Your ECR URI.
    - CPU/Memory: 1 vCPU / 2 GB RAM (Adjust based on load).
    - Environment Vars: `SAP_HOST`, `SAP_CLIENT`, etc.
    - Secrets: Map `SAP_PASSWORD` to the Secret ARN.
3.  Create a **Service**:
    - Launch Type: Fargate
    - Desired Tasks: 2 (for high availability)
    - Load Balancer: Application Load Balancer (create new).

## 6. Service Mapping

| User Requested Service   | Implementation Status                                         |
| :----------------------- | :------------------------------------------------------------ |
| **Amazon ECS (Fargate)** | ✅ **Core Compute**. Hosts the Docker container.              |
| **Amazon ECR**           | ✅ **Registry**. Stores the application image.                |
| **AWS IAM**              | ✅ **Security**. Roles for Task Execution and Bedrock access. |
| **Amazon VPC**           | ✅ **Network**. Isolates the environment.                     |
| **Amazon CloudWatch**    | ✅ **Logging**. Captures `stdout`/`stderr` from Flask.        |
| **AWS Secrets Manager**  | ✅ **Secrets**. Stores SAP credentials.                       |
| **AWS KMS**              | ✅ **Encryption**. Encrypts secrets and logs.                 |
| **Amazon Bedrock**       | 🔄 **AI**. Future replacement for Gemini.                     |
| **Amazon S3**            | ➕ **Optional**. Storage for large generated reports.         |
| **AWS CodePipeline**     | ➕ **Optional**. Automates the build/deploy steps above.      |

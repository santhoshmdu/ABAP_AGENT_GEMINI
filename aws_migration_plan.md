# AWS Migration Plan for MCP Application

This document outlines the steps to migrate your Flask application and its MCP server dependency to AWS, including the required IAM permissions.

## 1. Architecture Overview (AWS Fargate)

Since your application requires running both a Python Flask app and a Node.js MCP server in coordination, the best approach is to package them into a single Docker container deployed on **AWS ECS Fargate**.

- **Compute**: AWS Fargate (Serverless Containers).
- **Registry**: AWS ECR (Elastic Container Registry) to store your custom Docker image.
- **Networking**: VPC with Public Subnets (since your SAP endpoint is accessible over the internet).
- **Secrets**: AWS Secrets Manager (for `SAP_PASSWORD`, `GEMINI_API_KEY`).
- **Logs**: Amazon CloudWatch Logs.
- **Monitoring**: AWS CloudTrail for audit logs.

## 2. Service Mapping & Validation

You provided a comprehensive list of services. Here is how they fit into the architecture:

| Service                  | Purpose in this Architecture                                                                           | Status                         |
| :----------------------- | :----------------------------------------------------------------------------------------------------- | :----------------------------- |
| **Amazon ECS (Fargate)** | **Core Compute**. Runs the Docker container (Flask + MCP) without managing servers.                    | ✅ Essential                   |
| **Amazon ECR**           | **Registry**. Stores your Docker images.                                                               | ✅ Essential                   |
| **AWS IAM**              | **Security**. Manages permissions for the ECS Tasks (e.g., reading secrets).                           | ✅ Essential                   |
| **Amazon VPC**           | **Networking**. Provides the isolated network for your containers.                                     | ✅ Essential                   |
| **Amazon CloudWatch**    | **Observability**. Captures logs from Flask and MCP (stdout/stderr).                                   | ✅ Essential                   |
| **AWS Secrets Manager**  | **Security**. Securely stores `SAP_PASSWORD` and `GEMINI_API_KEY`.                                     | ✅ Essential                   |
| **AWS KMS**              | **Security**. Encrypts the secrets in Secrets Manager.                                                 | ✅ Essential                   |
| **Amazon Bedrock**       | **AI/ML**. Replaces Google Gemini for Generative AI (Requires code change).                            | 🔄 Optional (Migration target) |
| **Amazon Q Developer**   | **Dev Tool**. Assists with coding and troubleshooting in the IDE/Console.                              | ℹ️ Dev Helper                  |
| **AWS Lambda**           | **Compute**. Could be used for specific triggers (e.g., sending emails), but ECS handles the main app. | ➕ Add-on                      |
| **AWS Step Functions**   | **Orchestration**. Orchestrate complex multi-step workflows if needed.                                 | ➕ Add-on                      |
| **Amazon S3**            | **Storage**. Store generated reports, artifacts, or large logs.                                        | ➕ Add-on                      |
| **Amazon API Gateway**   | **Interface**. Can sit in front of the Load Balancer for advanced API management/throttling.           | ➕ Add-on                      |
| **AWS CodeBuild**        | **CI/CD**. Builds your Docker image automatically.                                                     | ✅ Recommended                 |
| **AWS CodePipeline**     | **CI/CD**. Orchestrates the deployment from Source -> Build -> ECS.                                    | ✅ Recommended                 |
| **AWS CloudTrail**       | **Compliance**. Audits API calls made in your AWS account.                                             | ✅ Recommended                 |

### ⚠️ Missing Components

1.  **Application Load Balancer (ALB)**: **CRITICAL**. You need this to expose your Fargate service to the public internet securely (HTTPS). It distributes traffic to your containers.
2.  **Amazon EFS (Optional)**: Your app writes to `feedback.log`. in Fargate, local storage is ephemeral (lost on restart). If you valid the logs, mount an EFS volume or switch logging to CloudWatch/S3.

## 3. Dockerizing the Application

A `Dockerfile` has been created in your project root. This file builds a single image containing both the MCP Server (Node.js) and your Flask Application (Python).

### Prerequisites

1.  Ensure you have the `abap-accelerator-q:3.2.1-node22` image loaded in your local Docker.
2.  Install AWS CLI and configure it with `aws configure`.

### Build & Push Steps

1.  **Create an ECR Repository**:

    ```bash
    aws ecr create-repository --repository-name mcp-app --region us-east-1
    ```

2.  **Authenticate Docker to ECR**:

    ```bash
    aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin <aws_account_id>.dkr.ecr.us-east-1.amazonaws.com
    ```

3.  **Build the Image**:

    ```bash
    docker build -t mcp-app .
    ```

4.  **Tag and Push**:
    ```bash
    docker tag mcp-app:latest <aws_account_id>.dkr.ecr.us-east-1.amazonaws.com/mcp-app:latest
    docker push <aws_account_id>.dkr.ecr.us-east-1.amazonaws.com/mcp-app:latest
    ```

## 3. IAM Service List & Permissions

To run this application securely, you need to configure two IAM Roles for ECS.

### A. ECS Task Execution Role

This role assumes the identity of the ECS agent to pull images and manage logs.

**Required Policies:**

1.  `AmazonECSTaskExecutionRolePolicy` (Managed Policy)
2.  **Inline Policy for Secrets Access** (Crucial for `SAP_PASSWORD`):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["secretsmanager:GetSecretValue", "kms:Decrypt"],
      "Resource": [
        "arn:aws:secretsmanager:us-east-1:*:secret:SAP_PASSWORD-*",
        "arn:aws:secretsmanager:us-east-1:*:secret:GEMINI_API_KEY-*"
      ]
    }
  ]
}
```

### B. ECS Task Role

This role is used by the application code itself (e.g., if you switch to Bedrock or access S3).

**Required Policies:**
If you plan to use **Amazon Bedrock** instead of Google Gemini:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "bedrock:InvokeModel",
      "Resource": "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-v2"
    }
  ]
}
```

## 4. ECS Task Definition Setup

When creating your Task Definition in the AWS Console:

1.  **Launch Type**: Fargate.
2.  **Container Definitions**:
    - **Image**: URI of your image in ECR.
    - **Port Mappings**: 5000 (TCP).
    - **Environment Variables**:
      - `SAP_HOST`: `s4h2024.infrabeat.com:44302`
      - `SAP_CLIENT`: `100`
      - `SAP_USERNAME`: `SANTHOSH.T`
      - `SAP_LANGUAGE`: `EN`
      - `SAP_SECURE`: `"true"`
      - `SAP_INSTANCE`: `"00"`
      - `MCP_COMMAND`: `node /app/dist/index.js` (Verify path inside container)
    - **Secrets**:
      - `SAP_PASSWORD`: ValueFrom -> ARN of the secret in Secrets Manager.
      - `GEMINI_API_KEY`: ValueFrom -> ARN of the secret in Secrets Manager.

## 5. Deployment Checklist

- [ ] Docker Image built and pushed to ECR.
- [ ] Secrets (SAP_PASSWORD, GEMINI_API_KEY) created in AWS Secrets Manager.
- [ ] ECS Cluster created (Fargate).
- [ ] Task Definition created with Execution Role and Task Role.
- [ ] Service created using the Task Definition.
- [ ] Security Group allows inbound traffic on port 5000.

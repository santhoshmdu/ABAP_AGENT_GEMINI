#!/bin/bash
set -e

# Setup secrets if provided via Environment Variables
# This is crucial for AWS Secrets Manager integration where secrets are passed as Env Vars
if [ -n "$SAP_PASSWORD" ]; then
    mkdir -p /run/secrets
    echo "$SAP_PASSWORD" > /run/secrets/sap_password
    echo "Generated /run/secrets/sap_password from environment variable."
fi

# Ensure MCP_COMMAND is set correctly for local execution if not overridden
# We assume the base image's working directory contains dist/index.js
if [ -z "$MCP_COMMAND" ]; then
    export MCP_COMMAND="node dist/index.js"
fi

# Start the Flask Application
# Using python directly for simplicity, but gunicorn is recommended for production
exec python app.py

# Use the local image as base. 
# IMPORTANT: You must ensure this image is available to the docker daemon.
FROM abap-accelerator-q:3.2.1-node22

# Install Python and dependencies
# checks/updates apt cache, installs python3, pip, and cleans up
USER root
RUN apt-get update && \
    apt-get install -y python3 python3-pip && \
    rm -rf /var/lib/apt/lists/*

# Set up the Flask Application
WORKDIR /app

# Copy the Flask application files
COPY requirements.txt .
RUN pip3 install --no-cache-dir -r requirements.txt

COPY app.py .
COPY list_models.py .
COPY utils/ utils/
COPY static/ static/
COPY templates/ templates/

# Copy the entrypoint script
COPY entrypoint.sh .
RUN chmod +x entrypoint.sh

# Expose the Flask port
EXPOSE 5000

# Set environment variables
ENV FLASK_APP=app.py
ENV FLASK_ENV=production
# Update MCP_COMMAND to run node locally instead of via docker compose
ENV MCP_COMMAND="node /app/dist/index.js"

# Start the application
ENTRYPOINT ["./entrypoint.sh"]

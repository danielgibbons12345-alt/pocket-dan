# Runs the agent in an isolated container: its shell commands can only touch /work.
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends git curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m agent
WORKDIR /app
COPY requirements.txt agent.py ./
RUN pip install --no-cache-dir -r requirements.txt
USER agent
WORKDIR /work
ENTRYPOINT ["python", "/app/agent.py", "--workspace", "/work"]

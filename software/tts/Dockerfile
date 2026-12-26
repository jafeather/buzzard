# The voice computer (server.py), started by provision/voice/compose.yaml. Build context: software/
FROM python:3.13-slim
WORKDIR /app/tts
COPY tts/requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock \
    && useradd --system buzzard && mkdir /voices && chown buzzard /voices
COPY tts/worker.py tts/server.py tts/LICENSE ./
COPY buzzard/voices.json /app/buzzard/voices.json
USER buzzard
ENV PYTHONUNBUFFERED=1
# Restarted in here if it ever stops: were the container to restart, the Tailscale container that shares its
# network would be cut off until it's restarted too.
CMD ["sh", "-c", "while :; do python server.py; echo 'stopped, starting again'; sleep 5; done"]

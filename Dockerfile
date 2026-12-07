# Text agent, offline demo, local JSON API and test suite in one image.
# Voice (LiveKit + microphone) is not containerised; see deployment/README.md.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

# The text pipeline uses only the Python standard library: requirements.txt installs nothing.
COPY . .
RUN useradd --create-home --uid 10001 agent && chown -R agent /app
USER agent

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=4)"

# Default: offline oracle agent (no API key, no cost). Override the command for other modes.
CMD ["python", "scripts/serve_text_api.py", "--host", "0.0.0.0", "--port", "8080"]

FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright CAREER_WATCHDOG_CONTAINER=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install --with-deps chromium --only-shell \
    && apt-get update \
    && apt-get install -y --no-install-recommends antiword tesseract-ocr tesseract-ocr-chi-sim fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 10001 careerwatchdog
COPY career_watchdog ./career_watchdog
COPY main.py .
COPY config/default.example.json ./config/
RUN mkdir -p data logs adapters/generated && chown -R careerwatchdog:careerwatchdog data logs adapters config
USER careerwatchdog
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health',timeout=3)"
CMD ["python", "main.py", "--no-browser", "--port", "8765"]

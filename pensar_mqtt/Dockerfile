FROM python:3.12-alpine
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && adduser -D -H appuser
COPY bridge.py run.sh ./
RUN chmod 755 /app/run.sh && chown -R appuser:appuser /app
USER appuser
CMD ["/app/run.sh"]

FROM python:3.12-alpine
ARG BUILD_ARCH
ARG BUILD_VERSION=0.1.0
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
LABEL io.hass.version="${BUILD_VERSION}" \
      io.hass.type="app" \
      io.hass.arch="${BUILD_ARCH}"
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && adduser -D -H appuser
COPY bridge.py run.sh ./
RUN chmod 755 /app/run.sh && chown -R appuser:appuser /app
USER appuser
CMD ["/app/run.sh"]

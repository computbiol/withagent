FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN groupadd --gid 10001 withagent \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin withagent \
    && mkdir -p /data \
    && chown -R withagent:withagent /app /data

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=withagent:withagent app ./app

USER withagent:withagent

EXPOSE 8000

CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]

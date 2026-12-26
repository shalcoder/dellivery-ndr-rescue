FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY app /app/app
COPY alembic.ini /app/alembic.ini
COPY alembic /app/alembic
COPY start-api.sh /app/start-api.sh
COPY start-worker.sh /app/start-worker.sh

RUN sed -i 's/\r$//' /app/start-api.sh /app/start-worker.sh \
    && chmod +x /app/start-api.sh /app/start-worker.sh

EXPOSE 8000

CMD ["/app/start-api.sh"]

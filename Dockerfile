FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/src
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY migrations ./migrations
COPY scripts ./scripts

RUN useradd --system app
USER app

EXPOSE 8000
# exec lets uvicorn receive the stop signal and finish open requests.
CMD ["sh", "-c", "exec uvicorn payment_terms.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]

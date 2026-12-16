FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=5000

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt

COPY . /app

EXPOSE 5000

# По умолчанию web+bot в одном процессе-супервизоре (Railway Volume на /data).
# docker-compose переопределяет command для раздельных сервисов web и bot.
CMD ["python", "entrypoint.py"]

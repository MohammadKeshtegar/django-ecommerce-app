FROM python:3.14-slim
LABEL maintainer="MohammadKeshtegar"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY ./requirements.txt /tmp/requirements.txt
COPY ./requirements.dev.txt /tmp/requirements.dev.txt
EXPOSE 8000

ARG DEV=false

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libpq-dev \
        libpq5 && \
    python -m venv /env && \
    /env/bin/pip install --upgrade pip && \
    /env/bin/pip install -r /tmp/requirements.txt && \
    if [ "$DEV" = "true" ]; then \
        /env/bin/pip install --no-cache-dir -r /tmp/requirements.dev.txt; \
    fi && \
    apt-get purge -y --auto-remove build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/* && \
    rm -rf /tmp/* && \
    adduser --disabled-password --no-create-home django-user

COPY ./app /app
WORKDIR /app

ENV PATH="/env/bin:$PATH"

USER django-user

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PRODUCTION=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY classes classes
COPY studio studio
COPY manage.py serve.py ./
RUN PRODUCTION=0 DATA_DIR=/tmp/build-check python manage.py makemigrations --check --dry-run && \
    PRODUCTION=0 DATA_DIR=/tmp/build-check python manage.py test
CMD ["python", "serve.py"]

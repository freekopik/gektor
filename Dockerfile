FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py reviews.py invoice.py ./
RUN mkdir /app/instance && chown 10001 /app/instance
COPY static static
COPY templates templates
COPY data data
USER 10001
EXPOSE 8000
CMD ["gunicorn","--bind=0.0.0.0:8000","--workers=2","--access-logfile=-","app:app"]


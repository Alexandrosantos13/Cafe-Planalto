FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY api.py .
CMD ["gunicorn","--bind","0.0.0.0:8000","--workers","1","--threads","16","api:app"]

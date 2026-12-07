FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY api.py cli.py search.py ingestion.py distributed.py answers.py ./
COPY corpus ./corpus
COPY web ./web
RUN useradd --create-home search && mkdir /data && chown search:search /data
USER search
ENV SEARCH_DB=/data/search.db
EXPOSE 8000
CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000"]

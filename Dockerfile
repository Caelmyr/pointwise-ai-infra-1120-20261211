FROM python:3.11-slim
WORKDIR /app
COPY src /app/src
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1
RUN mkdir -p /journal
EXPOSE 22920
CMD ["python", "-m", "toothwatch", "--journal", "/journal/inspection.ndjson", "serve", "--host", "0.0.0.0", "--port", "22920"]

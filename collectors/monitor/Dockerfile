FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir requests docker
COPY monitor.py .
CMD ["python", "monitor.py"]

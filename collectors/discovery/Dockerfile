FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir requests
COPY collect.py .
CMD ["python", "collect.py"]

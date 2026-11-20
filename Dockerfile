FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home app
COPY server.py traffic.py .
USER app
EXPOSE 8000
CMD ["python", "server.py"]

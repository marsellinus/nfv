FROM python:3.11-slim

WORKDIR /app
COPY honeypot.py /app/honeypot.py

RUN pip install --no-cache-dir flask

EXPOSE 9000
CMD ["python", "/app/honeypot.py"]

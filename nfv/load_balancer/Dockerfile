FROM python:3.11-slim

WORKDIR /app
COPY lb.py /app/lb.py

RUN pip install --no-cache-dir flask requests

EXPOSE 8081
CMD ["python", "/app/lb.py"]

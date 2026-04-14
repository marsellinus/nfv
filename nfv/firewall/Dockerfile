FROM python:3.11-slim

WORKDIR /app
COPY firewall.py /app/firewall.py

RUN pip install --no-cache-dir flask requests

EXPOSE 8080
CMD ["python", "/app/firewall.py"]

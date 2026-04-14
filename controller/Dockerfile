FROM python:3.10-slim

WORKDIR /app

COPY controller/launch_ryu.py /app/controller/launch_ryu.py

# Ryu packaging is sensitive to setuptools versions.
RUN pip install --no-cache-dir "setuptools<58" wheel \
    && pip install --no-cache-dir ryu==4.34

CMD ["python", "/app/controller/launch_ryu.py", "/app/controller/ryu_app.py"]

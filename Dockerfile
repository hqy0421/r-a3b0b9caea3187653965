FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv python3-tk xvfb xauth fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /workspace
COPY requirements.txt .
RUN /usr/bin/python3 -m venv --system-site-packages /opt/lensrail-env \
    && /opt/lensrail-env/bin/pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PATH=/opt/lensrail-env/bin:$PATH
CMD ["python", "-m", "lensrail"]

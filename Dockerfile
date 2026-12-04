# doubao2api-client — headless image.
#
# No browser and no browser engine: the only JS runtime is Node, and the only
# JS dependency is jsdom (a pure-JS DOM), which runs the signature SDK that
# ships inside the Doubao client.
#
# The vendor SDK itself is NOT in this repository (it is ByteDance code).
# Generate it from your own client copy and mount it:
#
#   python tools/extract_assets.py                 # writes signer/vendor/webmssdk.js
#   docker run -v "$PWD/signer/vendor:/app/signer/vendor:ro" ...
#
FROM node:22-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# python side: one dependency
COPY requirements.txt ./
RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --upgrade pip \
 && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

# node side: jsdom only (no browser binary is downloaded)
COPY signer/package.json signer/package-lock.json ./signer/
RUN cd signer && npm ci --omit=dev

COPY . .

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    DOUBAO_HOST=0.0.0.0 \
    DOUBAO_PORT=9090 \
    DOUBAO_SESSION_FILE=/data/doubao_session.json

VOLUME ["/data"]
EXPOSE 9090

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD node -e "fetch('http://127.0.0.1:9090/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"

CMD ["python", "-m", "doubao_client", "serve"]

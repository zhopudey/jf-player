#!/bin/bash
# Build and (re)start the `push` container on vaikuntha (.40). Config + state live in /mnt/cache/appdata/push.
# CLI inside it: docker exec push python -m pushapp ls tab
set -euo pipefail
cd "$(dirname "$0")"
H=root@10.0.10.40; B=/mnt/cache/appdata/push/build
ssh $H "mkdir -p $B && rm -rf $B/pushapp"
scp -qr Dockerfile .dockerignore pushapp $H:$B/
ssh $H "set -e; chown -R 99:100 /mnt/cache/appdata/push; cd $B && docker build -q -t push-app:latest . >/dev/null
docker rm -f push >/dev/null 2>&1 || true
docker run -d --name push --restart unless-stopped -p 8097:8097 \
  -v /mnt/user/data:/data -v /mnt/cache/appdata/push:/config push-app:latest >/dev/null
sleep 2; curl -sf http://127.0.0.1:8097/api/health && echo ' push up on :8097'"

#!/bin/bash
# Deploy script with SMS fix

set -e

echo "=== Deploying Paykar ILM Backend with SMS fix ==="

# Check if running on server
if [ ! -f "docker-compose.prod.yml" ]; then
    echo "Error: docker-compose.prod.yml not found"
    echo "Run this script from /home/ilm/backend directory"
    exit 1
fi

# Backup current env
cp .env .env.backup.$(date +%Y%m%d_%H%M%S) 2>/dev/null || true

# Disable SMS if not set
if ! grep -q "SMS_ENABLED" .env 2>/dev/null; then
    echo "SMS_ENABLED=false" >> .env
    echo "✅ Added SMS_ENABLED=false to .env"
else
    # Update existing value
    sed -i 's/SMS_ENABLED=.*/SMS_ENABLED=false/' .env
    echo "✅ Updated SMS_ENABLED to false in .env"
fi

# Rebuild and restart
echo "=== Rebuilding backend ==="
docker-compose -f docker-compose.prod.yml up -d --build backend

# Wait for healthcheck
echo "=== Waiting for healthcheck ==="
sleep 10

# Check status
if docker ps | grep -q "ilm_backend_prod"; then
    echo "✅ Backend is running"
    docker logs ilm_backend_prod --tail 20
else
    echo "❌ Backend failed to start"
    docker logs ilm_backend_prod --tail 50
    exit 1
fi

echo ""
echo "=== Deploy complete ==="
echo "SMS is now disabled. OTP codes will be logged."
echo "Check logs: docker logs ilm_backend_prod -f | grep OTP"

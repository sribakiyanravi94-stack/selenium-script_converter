#!/usr/bin/env bash
# Push local code changes to the deployment server and restart services.
# Usage:   ./scripts/deploy.sh user@server-ip [/remote/path]
# Example: ./scripts/deploy.sh admin@10.69.136.150 /opt/site24x7-migrate
set -euo pipefail

TARGET="${1:-}"
REMOTE_DIR="${2:-\$HOME/site24x7-migrate}"

if [ -z "$TARGET" ]; then
  echo "Usage: $0 user@server-ip [/remote/path]"
  echo "Example: $0 admin@10.69.136.150 /opt/site24x7-migrate"
  exit 1
fi

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVER_IP="${TARGET##*@}"

echo "========================================"
echo " Deploying to $TARGET:$REMOTE_DIR"
echo "========================================"

# 1. Sync all project files (skip generated/secret files)
echo ""
echo "[1/3] Syncing files..."
rsync -az --delete --progress \
  --exclude='.venv/' \
  --exclude='node_modules/' \
  --exclude='dist/' \
  --exclude='__pycache__/' \
  --exclude='*.pyc' \
  --exclude='.git/' \
  --exclude='backend/.env' \
  "$ROOT_DIR/" "$TARGET:$REMOTE_DIR/"

echo ""
echo "[2/3] Updating dependencies on server..."
ssh "$TARGET" bash << REMOTE
  set -e
  BACKEND_DIR="$REMOTE_DIR/backend"
  FRONTEND_DIR="$REMOTE_DIR/frontend"

  # Re-create venv if it was wiped, then install/update packages
  [ ! -d "\$BACKEND_DIR/.venv" ] && python3 -m venv "\$BACKEND_DIR/.venv"
  "\$BACKEND_DIR/.venv/bin/pip" install -r "\$BACKEND_DIR/requirements.txt" -q

  cd "\$FRONTEND_DIR"
  npm install --silent
REMOTE

echo ""
echo "[3/3] Restarting services on server..."
ssh "$TARGET" "sudo systemctl restart site24x7-backend site24x7-frontend 2>/dev/null \
  || { echo 'systemd not configured -- run setup.sh first or start manually'; }"

echo ""
echo "========================================"
echo " Deploy complete!"
echo " Frontend: http://$SERVER_IP:5173"
echo " Backend:  http://$SERVER_IP:8000"
echo "========================================"

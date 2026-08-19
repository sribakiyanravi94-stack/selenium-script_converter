#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
SERVICE_USER="${SERVICE_USER:-$(id -un)}"

echo "========================================"
echo " Site24x7 Migration Platform - Setup"
echo " Root : $ROOT_DIR"
echo " User : $SERVICE_USER"
echo "========================================"

# 1. System dependencies (Debian/Ubuntu)
echo ""
echo "[1/5] Checking system dependencies..."

if command -v apt-get >/dev/null 2>&1; then
  # Warnings are expected on air-gapped machines; continue even if some packages fail
  sudo apt-get update -qq 2>/dev/null || echo "  Warning: apt-get update failed (no internet?) -- continuing with cached packages."
  sudo apt-get install -y -q --fix-missing python3 python3-venv python3-pip curl ca-certificates 2>/dev/null \
    || echo "  Warning: some apt packages could not be downloaded -- will use whatever is already installed."

  NEED_NODE=0
  if ! command -v node >/dev/null 2>&1; then
    NEED_NODE=1
  else
    NODE_MAJOR=$(node -e "process.stdout.write(String(parseInt(process.versions.node)))" 2>/dev/null || echo "0")
    [ "$NODE_MAJOR" -lt 18 ] && NEED_NODE=1
  fi

  if [ "$NEED_NODE" = "1" ]; then
    echo "  Installing Node.js 20 LTS..."
    if curl -fsSL --connect-timeout 10 https://deb.nodesource.com/setup_20.x | sudo -E bash - -q 2>/dev/null; then
      sudo apt-get install -y -q --fix-missing nodejs 2>/dev/null \
        || echo "  Warning: nodejs could not be downloaded. Install it manually if needed."
    else
      echo "  Warning: cannot reach nodesource (no internet?). Install Node.js 18+ manually."
    fi
  fi
else
  echo "  Non-Debian system -- ensure python3, node 18+, npm are installed manually."
fi

echo "  python3 : $(python3 --version 2>&1)"
echo "  node    : $(node --version 2>&1)"
echo "  npm     : $(npm --version 2>&1)"

# 2. Python virtual environment (fall back to --user install if venv is unavailable)
echo ""
echo "[2/5] Setting up Python virtual environment..."
USE_VENV=0
if python3 -m venv "$BACKEND_DIR/.venv" 2>/dev/null; then
  USE_VENV=1
  "$BACKEND_DIR/.venv/bin/pip" install --upgrade pip -q
  "$BACKEND_DIR/.venv/bin/pip" install -r "$BACKEND_DIR/requirements.txt" -q
  echo "  Python packages installed (venv)."
else
  echo "  Warning: python3-venv unavailable -- installing packages with pip --user instead."
  rm -rf "$BACKEND_DIR/.venv"
  pip3 install --user -q -r "$BACKEND_DIR/requirements.txt" 2>/dev/null \
    || python3 -m pip install --user -q -r "$BACKEND_DIR/requirements.txt"
  echo "  Python packages installed (--user)."
fi

# 3. Frontend dependencies
echo ""
echo "[3/5] Installing frontend dependencies..."
cd "$FRONTEND_DIR"
npm install --silent
echo "  npm packages installed."

# 4. .env template
echo ""
echo "[4/5] Checking environment config..."
if [ ! -f "$BACKEND_DIR/.env" ]; then
  printf '%s\n' \
    '# Site24x7 Zoho OAuth credentials -- fill in before starting' \
    'ZOHO_TOKEN_URL=https://accounts.zoho.in/oauth/v2/token' \
    'ZOHO_CLIENT_ID=' \
    'ZOHO_CLIENT_SECRET=' \
    'ZOHO_REFRESH_TOKEN=' \
    > "$BACKEND_DIR/.env"
  echo "  Created backend/.env template -- fill in OAuth credentials before starting."
else
  echo "  backend/.env already exists -- keeping it."
fi

# 5. Systemd services
echo ""
echo "[5/5] Installing systemd services..."

if ! command -v systemctl >/dev/null 2>&1; then
  echo "  systemctl not found -- start manually with: bash scripts/start-all.sh"
  echo ""
  echo "========================================"
  echo " Setup complete! (start manually)"
  echo " bash $ROOT_DIR/scripts/start-all.sh"
  echo "========================================"
  exit 0
fi

# Resolve uvicorn: prefer venv, fall back to user-local, then PATH
if [ "$USE_VENV" = "1" ] && [ -f "$BACKEND_DIR/.venv/bin/uvicorn" ]; then
  UVICORN_BIN="$BACKEND_DIR/.venv/bin/uvicorn"
elif [ -f "$HOME/.local/bin/uvicorn" ]; then
  UVICORN_BIN="$HOME/.local/bin/uvicorn"
else
  UVICORN_BIN="$(command -v uvicorn)"
fi
NPM_BIN="$(command -v npm)"
SERVER_IP="$(hostname -I | awk '{print $1}')"

sudo tee /etc/systemd/system/site24x7-backend.service > /dev/null << SVCEOF
[Unit]
Description=Site24x7 Migration Platform - Backend API
After=network.target

[Service]
Type=simple
User=$SERVICE_USER
WorkingDirectory=$ROOT_DIR
ExecStart=$UVICORN_BIN api.main:app --host 0.0.0.0 --port 8000 --app-dir backend
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
SVCEOF

sudo tee /etc/systemd/system/site24x7-frontend.service > /dev/null << SVCEOF
[Unit]
Description=Site24x7 Migration Platform - Frontend
After=network.target

[Service]
Type=simple
User=$SERVICE_USER
WorkingDirectory=$FRONTEND_DIR
Environment="VITE_HMR_HOST=$SERVER_IP"
ExecStart=$NPM_BIN run dev
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
SVCEOF

sudo systemctl daemon-reload
sudo systemctl enable site24x7-backend site24x7-frontend
sudo systemctl restart site24x7-backend site24x7-frontend

echo "  Services installed and started."
echo ""
echo "========================================"
echo " Setup complete!"
echo " Frontend : http://$SERVER_IP:5173"
echo " Backend  : http://$SERVER_IP:8000"
echo ""
echo " Manage services:"
echo "   sudo systemctl status site24x7-backend"
echo "   sudo systemctl status site24x7-frontend"
echo "   journalctl -u site24x7-backend -f"
echo "   journalctl -u site24x7-frontend -f"
echo "========================================"

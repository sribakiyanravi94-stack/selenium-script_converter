#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUNDLE_NAME="site24x7-migrate-portable-$(date +%Y%m%d-%H%M%S).tar.gz"

cd "$ROOT_DIR"
tar \
  --exclude='./frontend/node_modules' \
  --exclude='./backend/.venv' \
  --exclude='./.git' \
  -czf "$BUNDLE_NAME" \
  backend frontend docs migration-inputs scripts COMPATIBILITY_TESTING_GUIDE.md

echo "Created bundle: $ROOT_DIR/$BUNDLE_NAME"

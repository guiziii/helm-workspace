#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_FILE="$SCRIPT_DIR/helm-ui.service"

if [ ! -f "$SERVICE_FILE" ]; then
  echo "Error: helm-ui.service not found in $SCRIPT_DIR"
  exit 1
fi

echo "Installing Helm UI service..."
echo "Make sure you've edited helm-ui.service with your username and paths first!"
echo ""

sudo cp "$SERVICE_FILE" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable helm-ui
sudo systemctl start helm-ui
sudo systemctl status helm-ui

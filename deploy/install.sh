#!/usr/bin/env bash
# MSU2 Web Console installer / upgrader (Linux x86_64 / arm64 / armv7).
#
#   sudo bash deploy/install.sh           # create venv, install deps, enable + start systemd service
#   bash deploy/install.sh --no-start     # same but do not start the service
#   sudo bash deploy/install.sh --uninstall
#
# All paths are resolved to absolute paths so the unit works from any cwd.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="$APP_DIR/.venv"
DATA_DIR="$APP_DIR/data"
ENV_FILE="$APP_DIR/.env"
SERVICE_NAME="msu2-web"
UNIT_PATH="/etc/systemd/system/${SERVICE_NAME}.service"
NO_START=0
UNINSTALL=0
for arg in "$@"; do
  case "$arg" in
    --no-start) NO_START=1 ;;
    --uninstall) UNINSTALL=1 ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

if [[ "$UNINSTALL" == "1" ]]; then
  systemctl disable --now "$SERVICE_NAME" 2>/dev/null || true
  rm -f "$UNIT_PATH"
  systemctl daemon-reload 2>/dev/null || true
  echo "removed systemd unit $UNIT_PATH (venv/data kept in $APP_DIR)"
  exit 0
fi

PYTHON_BIN="${PYTHON_BIN:-python3}"
echo "==> app dir : $APP_DIR"
echo "==> python  : $($PYTHON_BIN -V 2>&1)"

if [[ ! -x "$VENV_DIR/bin/python" ]]; then
  echo "==> creating venv at $VENV_DIR"
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi
echo "==> installing msu2-web (editable) and dependencies"
"$VENV_DIR/bin/pip" install --upgrade pip -q >/dev/null 2>&1 || true
"$VENV_DIR/bin/pip" install -e "$APP_DIR" -q

mkdir -p "$DATA_DIR"
if [[ ! -f "$ENV_FILE" ]]; then
  echo "==> writing $ENV_FILE from .env.example"
  cp "$APP_DIR/.env.example" "$ENV_FILE"
  sed -i "s|^MSU2_WEB_DATA=.*|MSU2_WEB_DATA=$DATA_DIR|" "$ENV_FILE"
fi
# make sure the data path in .env is absolute and points at this checkout
if grep -q '^MSU2_WEB_DATA=' "$ENV_FILE"; then
  sed -i "s|^MSU2_WEB_DATA=.*|MSU2_WEB_DATA=$DATA_DIR|" "$ENV_FILE"
else
  echo "MSU2_WEB_DATA=$DATA_DIR" >> "$ENV_FILE"
fi

if command -v systemctl >/dev/null 2>&1; then
  echo "==> installing systemd unit $UNIT_PATH"
  sed -e "s|__APP_DIR__|$APP_DIR|g" -e "s|__VENV__|$VENV_DIR|g" \
      "$APP_DIR/deploy/msu2-web.service.in" > "$UNIT_PATH"
  systemctl daemon-reload
  systemctl enable "$SERVICE_NAME" >/dev/null
  if [[ "$NO_START" == "0" ]]; then
    systemctl restart "$SERVICE_NAME"
    sleep 2
    systemctl --no-pager --lines=5 status "$SERVICE_NAME" || true
  fi
else
  echo "systemd not available; start manually:"
  echo "  set -a; . $ENV_FILE; set +a; exec $VENV_DIR/bin/python -m msu2_web"
fi

PORT="$(grep -E '^MSU2_WEB_PORT=' "$ENV_FILE" | tail -1 | cut -d= -f2 || true)"
PORT="${PORT:-8095}"
echo "==> done. Open http://<this-host>:${PORT}/  (data: $DATA_DIR)"

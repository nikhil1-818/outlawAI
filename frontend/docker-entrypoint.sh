#!/bin/sh
set -eu

API_BASE="${API_BASE_URL:-}"
OP_TOKEN="${DEMO_CONTROL_TOKEN:-}"

cat <<EOF > /usr/share/nginx/html/env-config.js
window.__APP_CONFIG__ = {
  API_BASE_URL: "${API_BASE}",
  OPERATOR_TOKEN: "${OP_TOKEN}"
};
EOF

exec "$@"

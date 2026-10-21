#!/bin/sh
set -eu
cd /app
load_secret() {
  [ -n "$2" ] && [ -r "$2" ] || { echo "$1 secret file is unreadable" >&2; exit 1; }
  secret_value=$(cat "$2")
  [ -n "$secret_value" ] || { echo "$1 secret file is empty" >&2; exit 1; }
  export "$1=$secret_value"
  unset secret_value
}
load_secret DEEPSEEK_API_KEY "${DEEPSEEK_API_KEY_FILE:-/run/secrets/deepseek_api_key}"
load_secret SALES_MAINTENANCE_TOKEN "${SALES_MAINTENANCE_TOKEN_FILE:-/run/secrets/maintenance_token}"
[ -r "${SALES_BUSINESS_AUTH_CONFIG:-/run/secrets/business_auth}" ] || { echo 'Business auth file is unreadable' >&2; exit 1; }
[ -d /app/.agentscope ] && [ -w /app/.agentscope ] || { echo 'State directory is not writable by UID 10001' >&2; exit 1; }
exec java -Xms128m -Xmx1536m -XX:+ExitOnOutOfMemoryError -Djava.io.tmpdir=/tmp -Dsales.sop.python=/opt/venv/bin/python -Dorg.slf4j.simpleLogger.defaultLogLevel=warn -cp '/app/app.jar:/app/lib/*' local.sales.HarnessServer

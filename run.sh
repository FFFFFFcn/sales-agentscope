#!/bin/sh
set -eu
PROJECT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -n "${DEEPSEEK_API_KEY_FILE:-}" ]; then
  [ -r "$DEEPSEEK_API_KEY_FILE" ] || { echo 'DeepSeek 密钥文件不可读。' >&2; exit 1; }
  DEEPSEEK_API_KEY=$(cat "$DEEPSEEK_API_KEY_FILE")
  [ -n "$DEEPSEEK_API_KEY" ] || { echo 'DeepSeek 密钥文件为空。' >&2; exit 1; }
  export DEEPSEEK_API_KEY
elif [ -z "${DEEPSEEK_API_KEY:-}" ] && [ -f "$PROJECT_DIR/.secrets/deepseek-api-key" ]; then
  DEEPSEEK_API_KEY=$(cat "$PROJECT_DIR/.secrets/deepseek-api-key")
  export DEEPSEEK_API_KEY
fi
exec "$PROJECT_DIR/mvnw" -q compile exec:java "$@"

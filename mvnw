#!/bin/sh
set -eu
PROJECT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
# Prefer the existing project tools when present, otherwise use the host toolchain.
if [ -x "$PROJECT_DIR/.tools/jdk/Contents/Home/bin/java" ]; then
  export JAVA_HOME="$PROJECT_DIR/.tools/jdk/Contents/Home"
  export PATH="$JAVA_HOME/bin:$PATH"
fi
if [ -x "$PROJECT_DIR/.tools/maven/bin/mvn" ]; then
  MAVEN="$PROJECT_DIR/.tools/maven/bin/mvn"
else
  MAVEN=$(command -v mvn || true)
fi
if [ -z "$MAVEN" ] || ! command -v java >/dev/null 2>&1; then
  echo '需要 Java 21 与 Maven，请查看 README.md。' >&2
  exit 1
fi
cd "$PROJECT_DIR"
exec "$MAVEN" "$@"

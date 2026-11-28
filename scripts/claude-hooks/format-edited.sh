#!/bin/sh
# PostToolUse hook: AI 가 편집한 Python 파일을 ruff 로 즉시 포맷한다 (빠른 것만).
# 도구가 없거나 실패해도 작업을 막지 않는다. 엄격한 검사는 Stop hook / make check 가 한다.

input=$(cat)
path=$(printf '%s' "$input" | sed -n 's/.*"file_path" *: *"\([^"]*\)".*/\1/p' | head -n1 | sed 's#\\#/#g')

case "$path" in
  *.py)
    command -v ruff >/dev/null 2>&1 && [ -f "$path" ] && ruff format -q "$path" >/dev/null 2>&1
    ;;
esac
exit 0

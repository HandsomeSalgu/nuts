#!/bin/sh
# PreToolUse hook: 안전 코드 경로(.claude/safety-paths.txt)에 대한 AI 편집을 차단한다.
# exit 2 + stderr 메시지 = 편집 거부, 메시지는 AI에게 전달된다.
# 한계: Edit/Write 계열 도구만 막는다. 셸 명령(sed -i 등)으로 우회하는 것까지는 막지 못하므로
# 안전 코드는 리뷰(사람 2인)가 최종 방어선이다.

input=$(cat)
root="${CLAUDE_PROJECT_DIR:-.}"

# JSON 에서 file_path 값을 꺼낸다 (jq 없이). Windows 경로의 \ 는 /로 바꾼다.
path=$(printf '%s' "$input" | sed -n 's/.*"\(file_path\|notebook_path\)" *: *"\([^"]*\)".*/\2/p' | head -n1 | sed 's#\\#/#g')
[ -z "$path" ] && exit 0

lower=$(printf '%s' "$path" | tr 'A-Z' 'a-z')

while IFS= read -r pattern; do
  case "$pattern" in ''|\#*) continue ;; esac
  pattern=$(printf '%s' "$pattern" | tr 'A-Z' 'a-z')
  # shellcheck disable=SC2254
  case "$lower" in
    $pattern)
      echo "안전 코드 편집 차단: $path (패턴: $pattern)" >&2
      echo "이 파일은 사람이 직접 수정한다. 변경이 필요하면 작업을 멈추고 담당자에게 알려라." >&2
      exit 2
      ;;
  esac
done < "$root/.claude/safety-paths.txt"

exit 0

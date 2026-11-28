#!/bin/sh
# Stop hook: AI 가 작업을 끝내려 할 때 변경 사항에 make check 를 돌린다.
# 실패하면 exit 2 로 종료를 막고, 오류 출력을 AI 에게 돌려줘 스스로 고치게 한다.
# 결과는 .claude/logs/check-log.csv 에 남긴다 (check 1회 통과율 측정용, 로컬 전용).

input=$(cat)
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0

# 변경이 없으면(질문만 한 세션 등) 검사하지 않는다
[ -z "$(git status --porcelain 2>/dev/null)" ] && exit 0

# 이미 한 번 막힌 뒤의 재시도인지 (첫 시도 통과율 계산용 + 무한 루프 방지)
retry=0
printf '%s' "$input" | grep -q '"stop_hook_active" *: *true' && retry=1

# 훅 시간 제한(.claude/settings.json 300초)보다 오래 걸리는 검사는 건너뛴다 (백엔드 테스트, scripts/check.d/backend.sh)
out=$(CHECK_QUICK=1 sh scripts/check.sh 2>&1)
status=$?

mkdir -p .claude/logs
log=.claude/logs/check-log.csv
[ -f "$log" ] || echo "timestamp,user,branch,retry,result" > "$log"
printf '%s,%s,%s,%s,%s\n' \
  "$(date '+%Y-%m-%dT%H:%M:%S')" \
  "$(git config user.name 2>/dev/null | tr ',' ' ')" \
  "$(git symbolic-ref --short HEAD 2>/dev/null)" \
  "$retry" \
  "$([ "$status" -eq 0 ] && echo pass || echo fail)" >> "$log"

if [ "$status" -ne 0 ]; then
  # 두 번째 시도에서도 실패하면 더 막지 않고 사람에게 넘긴다 (무한 루프 방지)
  if [ "$retry" -eq 1 ]; then
    echo "make check 가 계속 실패한다. 아래 내용을 사용자에게 보고하고 멈춰라." >&2
  else
    echo "make check 실패 - 아래 오류를 고친 뒤 다시 시도하라:" >&2
  fi
  printf '%s\n' "$out" >&2
  [ "$retry" -eq 1 ] && exit 0
  exit 2
fi
exit 0

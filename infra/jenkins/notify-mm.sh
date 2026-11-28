#!/bin/sh
# Jenkins 빌드 결과를 Mattermost 채널로 보낸다. 성공·실패 모두 알린다.
#   sh infra/jenkins/notify-mm.sh 성공|실패
# MM_WEBHOOK(Incoming Webhook URL)은 Jenkins Credentials(mm-webhook)에서 넣어 준다.
# 알림이 실패해도 빌드 결과는 바꾸지 않는다.

result="$1"
case "$result" in
  성공) icon=":white_check_mark:" ;;
  *) icon=":x:" ;;
esac

commit=$(printf '%s' "${GIT_COMMIT:-}" | cut -c1-7)
text="$icon **$JOB_NAME #$BUILD_NUMBER $result**"
[ -n "${BRANCH_NAME:-}" ] && text="$text · \`$BRANCH_NAME\` $commit"
text="$text · [로그]($BUILD_URL)"

# JSON 문자열 안에 들어가므로 역슬래시와 큰따옴표를 이스케이프한다
text=$(printf '%s' "$text" | sed 's/\\/\\\\/g; s/"/\\"/g')

curl -fsS -m 10 -H 'Content-Type: application/json' \
  -d "{\"text\": \"$text\"}" "$MM_WEBHOOK" >/dev/null ||
  echo "Mattermost 알림 실패" >&2
exit 0

#!/bin/sh
# 백엔드 테스트: backend/ 에서 ./gradlew test.
# Testcontainers 로 PostgreSQL·EMQX 를 띄우므로 Docker 가 켜져 있어야 하고, 전체가 몇 분 걸린다. 그래서 아래 때는 건너뛴다.
#   - Jenkins: Check 단계는 Docker 가 없는 Jenkins 컨테이너에서 돈다. 백엔드 테스트는 'Backend test' 단계가 호스트에서 돌린다 (infra/Jenkinsfile).
#   - CHECK_QUICK=1: AI 작업 종료 훅(scripts/claude-hooks/stop-check.sh)처럼 시간 제한이 짧은 곳.
#   - backend/ 가 origin/develop 에서 갈라진 뒤로 바뀌지 않았을 때 (커밋하지 않은 변경 포함). BACKEND_TEST=1 이면 그래도 돌린다.
#   - Docker 가 꺼져 있을 때.
cd "$(git rev-parse --show-toplevel)" || exit 1

if [ -n "${JENKINS_URL:-}" ]; then
  echo "Jenkins - 백엔드 테스트는 'Backend test' 단계에서 돈다. 여기서는 건너뜀"
  exit 0
fi

if [ "${CHECK_QUICK:-}" = "1" ]; then
  echo "CHECK_QUICK=1 - 백엔드 테스트 건너뜀 (몇 분 걸린다). 끝내기 전에 make check 로 따로 돌린다"
  exit 0
fi

if [ "${BACKEND_TEST:-}" != "1" ]; then
  # origin/develop 이 없으면(fetch 전) 비교하지 않고 돌린다
  base=$(git merge-base HEAD origin/develop 2>/dev/null)
  if [ -n "$base" ] && [ -z "$(git diff --name-only "$base" -- backend/)" ] \
    && [ -z "$(git ls-files --others --exclude-standard -- backend/)" ]; then
    echo "backend/ 변경 없음 (origin/develop 기준) - 백엔드 테스트 건너뜀. 그래도 돌리려면 BACKEND_TEST=1 make check"
    exit 0
  fi
fi

if ! command -v docker >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
  echo "Docker 꺼짐 - 백엔드 테스트 건너뜀 (Testcontainers 가 PostgreSQL·EMQX 를 띄운다. Docker Desktop 을 켜고 다시 실행)"
  exit 0
fi

cd backend || exit 1
# gradlew 는 실행 권한 없이 커밋되어 있다
sh ./gradlew test

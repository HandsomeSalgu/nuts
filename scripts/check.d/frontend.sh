#!/bin/sh
# 프론트 검사: frontend/ 에서 lint, build(tsc 포함), vitest 단위 테스트.
# 아래 때는 건너뛴다.
#   - frontend/ 가 origin/develop 에서 갈라진 뒤로 바뀌지 않았을 때 (커밋하지 않은 변경 포함). FRONTEND_TEST=1 이면 그래도 돌린다.
#   - npm 이나 frontend/node_modules 가 없을 때 (cd frontend && npm ci 뒤 다시). Jenkins Check 단계도 아직 npm ci 를 하지 않아 건너뛴다.
cd "$(git rev-parse --show-toplevel)" || exit 1

if [ "${FRONTEND_TEST:-}" != "1" ]; then
  # origin/develop 이 없으면(fetch 전) 비교하지 않고 돌린다
  base=$(git merge-base HEAD origin/develop 2>/dev/null)
  if [ -n "$base" ] && [ -z "$(git diff --name-only "$base" -- frontend/)" ] \
    && [ -z "$(git ls-files --others --exclude-standard -- frontend/)" ]; then
    echo "frontend/ 변경 없음 (origin/develop 기준) - 프론트 검사 건너뜀. 그래도 돌리려면 FRONTEND_TEST=1 make check"
    exit 0
  fi
fi

if ! command -v npm >/dev/null 2>&1 || [ ! -d frontend/node_modules ]; then
  echo "npm 또는 frontend/node_modules 없음 - 프론트 검사 건너뜀 (cd frontend && npm ci 뒤 다시 실행)"
  exit 0
fi

cd frontend || exit 1
npm run --silent lint && npm run --silent build && npm test --silent

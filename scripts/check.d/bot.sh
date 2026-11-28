#!/bin/sh
# 수정 요청 봇 테스트. bot/ 은 uv 로 따로 의존성을 관리하므로 공통 pytest 단계 대신 여기서 돌린다.
cd "$(git rev-parse --show-toplevel)/bot" || exit 1

if ! command -v uv >/dev/null 2>&1; then
  # Jenkins 에서는 건너뛰지 않는다 (이미지에 uv 가 있어야 한다: infra/jenkins/Dockerfile)
  if [ -n "${JENKINS_URL:-}" ]; then
    echo "uv 미설치: Jenkins 이미지에 uv 가 필요함"
    exit 1
  fi
  echo "uv 미설치 - 봇 테스트 건너뜀 (설치: https://docs.astral.sh/uv/getting-started/installation/)"
  exit 0
fi

uv run --frozen pytest -q -p no:warnings

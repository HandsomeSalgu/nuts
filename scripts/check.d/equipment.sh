#!/bin/sh
# 설비 게이트웨이 테스트 (equipment/gateway).
# equipment/gateway 는 uv 로 따로 의존성(paho-mqtt, numpy)을 관리하므로 공통 pytest 단계 대신 여기서 돌린다.
# 실제 브로커 시험(tests/test_mqtt_live.py)은 GATEWAY_TEST_BROKER 가 있을 때만 돈다.
cd "$(git rev-parse --show-toplevel)/equipment/gateway" || exit 1

if ! command -v uv >/dev/null 2>&1; then
  # Jenkins 에서는 건너뛰지 않는다 (이미지에 uv 가 있어야 한다: infra/jenkins/Dockerfile)
  if [ -n "${JENKINS_URL:-}" ]; then
    echo "uv 미설치: Jenkins 이미지에 uv 가 필요함"
    exit 1
  fi
  echo "uv 미설치 - 설비 게이트웨이 테스트 건너뜀 (설치: https://docs.astral.sh/uv/getting-started/installation/)"
  exit 0
fi

uv run --frozen pytest -q -p no:cacheprovider

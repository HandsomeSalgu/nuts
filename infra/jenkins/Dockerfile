# Jenkins + 저장소 검사 도구 (scripts/check.sh 가 쓰는 ruff, gitleaks, python3, pytest, uv).
# 버전은 팀 로컬 환경과 맞춘다. 올릴 때는 ARG 값만 바꾸고 docker compose up -d --build jenkins
FROM jenkins/jenkins:lts

ARG RUFF_VERSION=0.12.0
ARG GITLEAKS_VERSION=8.30.1
ARG UV_VERSION=0.12.5

USER root
# python3: 노트북 출력 셀 검사(scripts/check_notebooks.py, 표준 라이브러리만 사용)
# python3-pytest: robot 테스트(scripts/check.d/robot.sh, 표준 라이브러리만 사용)
# uv: 봇 테스트(scripts/check.d/bot.sh). 봇 의존성과 Python 은 uv 가 받아 jenkins_home 캐시에 둔다
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-pytest \
 && rm -rf /var/lib/apt/lists/* \
 && curl -fsSL "https://github.com/astral-sh/ruff/releases/download/${RUFF_VERSION}/ruff-x86_64-unknown-linux-gnu.tar.gz" \
      | tar -xz -C /usr/local/bin --strip-components=1 ruff-x86_64-unknown-linux-gnu/ruff \
 && curl -fsSL "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz" \
      | tar -xz -C /usr/local/bin gitleaks \
 && curl -fsSL "https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/uv-x86_64-unknown-linux-gnu.tar.gz" \
      | tar -xz -C /usr/local/bin --strip-components=1 uv-x86_64-unknown-linux-gnu/uv \
 && python3 --version && python3 -m pytest --version && ruff --version && gitleaks version && uv --version
USER jenkins

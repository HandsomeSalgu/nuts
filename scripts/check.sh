#!/bin/sh
# 품질 검사 진입점. push 전에 `make check`(또는 `sh scripts/check.sh`)로 실행한다.
#   sh scripts/check.sh            전체 검사
#   sh scripts/check.sh --staged   staged 파일만 (pre-commit 훅이 사용, 빠름)
#
# 공통 검사만 여기에 둔다. 파트별 검사(colcon test, 펌웨어 호스트 테스트, npm 등)는
# scripts/check.d/<파트>.sh 로 추가하면 자동으로 함께 실행된다 (이 파일을 고칠 필요 없음).
# 도구가 설치돼 있지 않으면 설치 안내를 출력한다.

cd "$(git rev-parse --show-toplevel)" || exit 1

# ROS 를 source 한 셸은 PYTHONPATH 에 ROS 파이썬 패키지가 들어 있다. 그대로 두면 pytest 가 ROS 의
# launch_testing 플러그인을 불러오다 실패한다(lark·yaml 없음). 검사는 모두 ROS 없이 돌므로 지운다.
unset PYTHONPATH

mode=full
[ "$1" = "--staged" ] && mode=staged

fail=0
skipped=""

step() { printf '\n== %s\n' "$1"; }
have() { command -v "$1" >/dev/null 2>&1; }

# 검사 대상 파일 목록 (삭제된 파일 제외)
list_files() { # $1: git pathspec
  if [ "$mode" = "staged" ]; then
    git diff --cached --name-only --diff-filter=ACM -- "$1"
  else
    git ls-files -- "$1"
  fi
}

# --- 비밀키 검사 (gitleaks) ---
step "gitleaks (비밀키 검사)"
if have gitleaks; then
  if [ "$mode" = "staged" ]; then
    gitleaks protect --staged --redact --no-banner || fail=1
  else
    gitleaks detect --redact --no-banner || fail=1
  fi
else
  echo "gitleaks 미설치 - 건너뜀 (설치: https://github.com/gitleaks/gitleaks#installing)"
  skipped="$skipped gitleaks"
fi

# --- Python: lint + 포맷 + 테스트 (ruff, pytest) ---
py_files=$(list_files '*.py')
if [ -n "$py_files" ]; then
  step "ruff (Python lint/포맷)"
  if have ruff; then
    # shellcheck disable=SC2086 — 파일명에 공백이 없다는 전제 (파이썬 모듈 이름 규칙)
    ruff check $py_files || fail=1
    ruff format --check $py_files || fail=1
  else
    echo "ruff 미설치: pip install ruff"
    fail=1
  fi

  # 테스트는 전체 모드에서만 돌린다 (pre-commit 은 빠르게 유지).
  # bot/ 은 자체 환경(uv)이 있어 scripts/check.d/bot.sh 가 따로 돌린다.
  if [ "$mode" = "full" ] && [ -n "$(git ls-files 'test_*.py' '*_test.py' 'tests/*.py' ':!bot/')" ]; then
    step "pytest"
    if have pytest; then
      pytest -q || fail=1
    else
      echo "pytest 미설치: pip install pytest"
      fail=1
    fi
  fi
fi

# --- Jupyter 노트북: 출력 셀이 남아 있으면 실패 ---
if [ -n "$(list_files '*.ipynb')" ]; then
  step "notebook (출력 셀 검사)"
  if have python; then py=python; elif have python3; then py=python3; else py=""; fi
  if [ -n "$py" ]; then
    if [ "$mode" = "staged" ]; then
      "$py" scripts/check_notebooks.py --staged || fail=1
    else
      "$py" scripts/check_notebooks.py || fail=1
    fi
  else
    echo "python 미설치: 노트북 출력 검사를 할 수 없음"
    fail=1
  fi
fi

# --- 파트별 검사 (scripts/check.d/*.sh) ---
if [ "$mode" = "full" ]; then
  for f in scripts/check.d/*.sh; do
    [ -f "$f" ] || continue
    step "$f"
    sh "$f" || fail=1
  done
fi

printf '\n'
if [ -n "$skipped" ]; then
  echo "건너뜀:$skipped"
fi
if [ "$fail" -ne 0 ]; then
  echo "check 실패 - 위 오류를 고친 뒤 다시 실행하세요."
  exit 1
fi
echo "check 통과"

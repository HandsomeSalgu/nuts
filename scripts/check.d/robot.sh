#!/bin/sh
# robot/ 의 ROS 없이 도는 파이썬 단위 테스트 (지시 실행 코어, 관절 목표 입구, 원격 조작 세션, Pi 장치 이름 규칙, LiDAR 패킷, 실물 SLAM 설정, 기록기, mock_server 검사, 데이터셋 변환기).
# 공통 pytest 단계는 루트의 test_*.py 만 잡아서 여기서 따로 돌린다.
# 기록기가 datetime.UTC 를 써서 Python 3.11 이상이 필요하다. 시스템 python3 가 그보다 낮으면(Ubuntu 22.04 는 3.10) uv 로 3.12 를 쓴다.
cd "$(git rev-parse --show-toplevel)" || exit 1

# 이 파일만 따로 돌려도 ROS 셸의 PYTHONPATH 가 섞이지 않게 한다 (scripts/check.sh 와 같은 이유)
unset PYTHONPATH
# robot/ 에는 .gitignore 가 없어 캐시 폴더가 작업 트리에 남는다
export PYTHONDONTWRITEBYTECODE=1
tests="robot/src/robot_isaac/test robot/src/mm_connectivity/test robot/src/mm_teleop/test robot/src/mm_drivers/test robot/src/mm_bringup/test robot/rpi/test robot/tools/mock_server robot/tools/dataset"

# 원격 조작(mm_teleop) 테스트가 numpy 를 쓴다. numpy 가 없는 시스템 python(Jenkins 이미지: python3-pytest 만)은
# 고르지 않고 아래 uv 경로(numpy 포함)로 넘긴다
for c in python3 python3.13 python3.12 python3.11 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys, pytest, numpy; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    # shellcheck disable=SC2086 — 경로에 공백이 없다
    exec "$c" -m pytest -q -p no:cacheprovider $tests
  fi
done

if command -v uv >/dev/null 2>&1; then
  # shellcheck disable=SC2086
  exec uv run --no-project --python 3.12 --with pytest --with pyyaml --with numpy python -m pytest -q -p no:cacheprovider $tests
fi

if [ -n "${JENKINS_URL:-}" ]; then
  echo "Python 3.11 이상 + pytest + numpy 인 python 도, uv 도 없음: Jenkins 이미지에 필요함"
  exit 1
fi
echo "Python 3.11 이상 + pytest + numpy(또는 uv) 없음 - robot 테스트 건너뜀"
exit 0

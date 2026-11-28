#!/bin/bash
# 로봇 코드(robot/)를 Pi 에 배포하고 빌드한다. Jenkins 자동 배포가 생기기 전까지
# PC 에서 사람이 돌린다. 팔을 움직이거나 서비스를 다시 시작하지는 않는다 (토크가 켜지는 일이라 사람이 한다).
#
#   robot/rpi/deploy.sh [호스트] [git 참조]      기본: mm-01, HEAD
#
# 1. 커밋된 내용만 보낸다 (git archive, 커밋 안 한 변경은 빠진다). 줄바꿈은 LF 로 보낸다:
#    PC 에 core.autocrlf=true 가 켜져 있으면 git archive 도 CRLF 로 바꿔서 파이썬 노드 첫 줄이
#    `python3\r` 이 되어 exit code 127 로 죽는다 (11/16 겪음). 그래서 archive 에서만 autocrlf 를 끈다.
# 2. Pi 의 ~/mm/releases/<커밋>/robot 에 풀고 실물에 필요한 패키지만 빌드한다
#    (robot_moveit_config 와 그 의존성: so101_hardware, mm_teleop, mm_connectivity, mm_interfaces 등,
#    그리고 mm_bringup: 실물 SLAM launch 와 그 의존성 mm_drivers(LiDAR)·slam_toolbox).
#    빌드 기록은 ~/mm/releases/<커밋>/build.log. 같은 커밋이 이미 빌드돼 있으면 다시 빌드하지 않는다.
# 3. 빌드가 성공하면 ~/mm/current 를 그 릴리스로 바꾸고, 릴리스는 최근 3개만 남긴다 (current 는 남긴다).
# 4. Pi 에 설치된 udev 규칙(장치 이름 /dev/servo_bus 등)이 이 커밋의 규칙과 다르면 알린다.
#    설치는 sudo 비밀번호가 필요해 사람이 한다 (robot/rpi/README.md '장치 이름 고정').
#
# Pi 에서 쓰기: source ~/mm/current/robot/rpi/mm_env.sh
set -euo pipefail

host=${1:-mm-01}
ref=${2:-HEAD}
keep=3

cd "$(git rev-parse --show-toplevel)"
sha=$(git rev-parse --short=10 "${ref}^{commit}")
if [ -n "$(git status --porcelain -- robot)" ]; then
  echo "주의: robot/ 에 커밋하지 않은 변경이 있다. 커밋 $sha 의 내용만 보낸다"
fi
echo "== $ref ($sha) → $host:~/mm/releases/$sha"

if ssh "$host" "test -f ~/mm/releases/$sha/BUILD_OK"; then
  echo "이미 빌드돼 있다. current 만 바꾼다"
else
  # 빌드에 실패한 같은 커밋이 남아 있으면 지우고 다시 푼다 (current 는 BUILD_OK 인 릴리스만 가리킨다)
  git -c core.autocrlf=false archive --format=tar "$sha" robot | gzip |
    ssh "$host" "set -e; d=\$HOME/mm/releases/$sha; rm -rf \"\$d\"; mkdir -p \"\$d\"; tar -xzf - -C \"\$d\""
  echo "== 빌드 (Pi 5 에서 몇 분 걸린다)"
  # 아래 heredoc 의 $sha 는 PC 에서, \$ 는 Pi 에서 푼다
  ssh "$host" bash -s <<EOF
set -euo pipefail
cd "\$HOME/mm/releases/$sha/robot"
# conda(miniforge) 를 PATH 에서 빼고 시스템 파이썬으로 빌드한다 (conda 파이썬에는 catkin_pkg 가 없다)
export PATH=\$(echo "\$PATH" | tr ":" "\n" | grep -v miniforge3 | paste -sd:)
unset CONDA_PREFIX CONDA_DEFAULT_ENV CONDA_SHLVL CONDA_PYTHON_EXE CONDA_EXE PYTHONPATH
set +u
source /opt/ros/jazzy/setup.bash
set -u
if colcon build --packages-up-to robot_moveit_config mm_bringup \
    --cmake-args -DPython3_EXECUTABLE=/usr/bin/python3 > ../build.log 2>&1; then
  touch ../BUILD_OK
  tail -3 ../build.log
else
  tail -30 ../build.log
  echo "빌드 실패: ~/mm/releases/$sha/build.log"
  exit 1
fi
EOF
fi

ssh "$host" bash -s <<EOF
set -euo pipefail
cd "\$HOME/mm"
ln -sfn "releases/$sha" current
ls -1dt releases/*/ | tail -n +$((keep + 1)) | while read -r old; do
  [ "\$(readlink -f "\$old")" = "\$(readlink -f current)" ] && continue
  rm -rf "\$old"
  echo "지움: \$old"
done
echo "current → \$(readlink current)"
rules=current/robot/rpi/udev/70-robot-devices.rules
if [ -f "\$rules" ] && ! cmp -s "\$rules" /etc/udev/rules.d/70-robot-devices.rules; then
  echo "주의: Pi 의 /etc/udev/rules.d/70-robot-devices.rules 가 이 커밋의 규칙과 다르거나 없다 (장치 이름 /dev/servo_bus 등)."
  echo "      robot/rpi/README.md '장치 이름 고정'대로 설치한다 (sudo, 사람)"
fi
EOF
echo "== 끝. Pi 에서: source ~/mm/current/robot/rpi/mm_env.sh"

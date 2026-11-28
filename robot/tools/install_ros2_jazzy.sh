#!/usr/bin/env bash
# ROS 2 Jazzy + Gazebo Harmonic (ros_gz) + MoveIt 2 설치 스크립트 — Ubuntu 24.04 (시뮬레이터 PC)
set -euo pipefail

if [[ $EUID -eq 0 ]]; then
  echo "sudo 없이 일반 사용자로 실행하세요: bash $0" >&2
  exit 1
fi

sudo -v

echo "== 1. 기본 도구 및 universe 저장소 =="
sudo apt update
sudo apt install -y software-properties-common curl
sudo add-apt-repository -y universe

echo "== 2. ROS 2 apt 저장소 (ros2-apt-source) =="
ROS_APT_SOURCE_VERSION=$(curl -s https://api.github.com/repos/ros-infrastructure/ros-apt-source/releases/latest | grep -F '"tag_name"' | awk -F'"' '{print $4}')
CODENAME=$(. /etc/os-release && echo "$VERSION_CODENAME")
TMP_DEB=$(mktemp --suffix=.deb)
curl -fL -o "$TMP_DEB" "https://github.com/ros-infrastructure/ros-apt-source/releases/download/${ROS_APT_SOURCE_VERSION}/ros2-apt-source_${ROS_APT_SOURCE_VERSION}.${CODENAME}_all.deb"
sudo dpkg -i "$TMP_DEB"
rm -f "$TMP_DEB"

echo "== 3. ROS 2 Jazzy Desktop + 개발 도구 + ros_gz (Gazebo Harmonic 포함) =="
sudo apt update
sudo apt upgrade -y
sudo apt install -y ros-jazzy-desktop ros-dev-tools ros-jazzy-ros-gz

echo "== 4. MoveIt 2 · ros2_control · 원격 확인 · 온도 센서 =="
# robot_moveit_config, foxglove.sh, temp_watch.sh(k10temp/coretemp) 가 쓴다
sudo apt install -y ros-jazzy-moveit ros-jazzy-pick-ik ros-jazzy-ros2-control ros-jazzy-ros2-controllers \
  ros-jazzy-foxglove-bridge lm-sensors

echo "== 5. rosdep 초기화 =="
if [[ ! -f /etc/ros/rosdep/sources.list.d/20-default.list ]]; then
  sudo rosdep init
fi
rosdep update

echo "== 6. ~/.bashrc 설정 =="
add_line() { grep -qxF "$1" ~/.bashrc || echo "$1" >> ~/.bashrc; }
add_line 'source /opt/ros/jazzy/setup.bash'
# Wayland 세션에서 Gazebo GUI 렌더링 문제 회피
add_line 'export QT_QPA_PLATFORM=xcb'

echo
echo "설치 완료. 새 터미널을 열거나 'source ~/.bashrc' 후 확인:"
echo "  ros2 --help"
echo "  gz sim shapes.sdf"
echo "  ros2 launch ros_gz_sim gz_sim.launch.py gz_args:=shapes.sdf"

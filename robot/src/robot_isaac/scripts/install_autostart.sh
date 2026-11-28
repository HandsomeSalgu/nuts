#!/usr/bin/env bash
# VM 부팅 시 MoveIt 자동 실행을 systemd에 등록한다. 처음 한 번 실행.
# Isaac 컨테이너는 docker 재시작 정책(isaac_up.sh)으로 따로 뜨고, spawner가 Isaac을 기다린다.
# 인자는 moveit_up.sh 로 넘긴다: install_autostart.sh rosbridge:=true foxglove:=true
# 해제: sudo systemctl disable --now isaac-moveit
set -euo pipefail

ROS_WS=${ROS_WS:-$HOME/ws}
script="$ROS_WS/install/robot_isaac/share/robot_isaac/scripts/moveit_up.sh"
[ -x "$script" ] || {
    echo "없음: $script (robot_isaac 빌드 먼저)" >&2
    exit 1
}

sudo tee /etc/systemd/system/isaac-moveit.service >/dev/null <<EOF
[Unit]
Description=MoveIt for Isaac Sim (robot_isaac)
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
User=$USER
Environment=ROS_WS=$ROS_WS HOME=$HOME
ExecStart=$script $*

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable isaac-moveit.service
echo "등록됨: 다음 부팅부터 MoveIt이 tmux 세션 isaac 에서 자동으로 뜬다"

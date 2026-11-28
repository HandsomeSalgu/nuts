#!/usr/bin/env bash
# MoveIt(move_group + 제어기 spawner)을 tmux 세션의 창 0 에서 띄운다.
# 이미 떠 있으면 끄고 다시 띄운다. 보기: tmux attach -r -t isaac
# 인자는 launch 로 넘긴다: moveit_up.sh rosbridge:=true foxglove:=true
set -euo pipefail

ROS_WS=${ROS_WS:-$HOME/ws}
SESSION=${SESSION:-isaac}
cmd="export FASTDDS_BUILTIN_TRANSPORTS=UDPv4; source /opt/ros/jazzy/setup.bash; source $ROS_WS/install/setup.bash; ros2 launch robot_isaac moveit_isaac.launch.py $*"

# Isaac 이 /clock 을 낼 때까지 기다린다 (부팅 직후 1~2분). 제어기는 지금 떠 있는 Isaac 에 올라가므로
# Isaac 이 재시작되면 이 스크립트를 다시 실행해야 한다.
set +u
export FASTDDS_BUILTIN_TRANSPORTS=UDPv4
source /opt/ros/jazzy/setup.bash
set -u
for _ in $(seq 1 60); do
    timeout 5 ros2 topic echo --once /clock >/dev/null 2>&1 && break
    sleep 5
done

tmux has-session -t "$SESSION" 2>/dev/null || tmux new-session -d -s "$SESSION" -x 200 -y 50
tmux send-keys -t "$SESSION:0" C-c
sleep 2
tmux send-keys -t "$SESSION:0" "clear; $cmd" Enter
echo "MoveIt 시작됨: tmux attach -r -t $SESSION"

#!/bin/bash
# CPU 온도를 1초마다 기록하고, 한계(기본 88°C) 이상이면 시뮬레이터·ROS 프로세스를 모두 끈다.
#   temp_watch.sh [로그파일]        기본 /tmp/temp.log, 끝낼 때 kill (pkill -f temp_watch.sh)
#   TEMP_LIMIT=85 temp_watch.sh     한계 바꾸기
source "$(dirname "$0")/common.sh"
LOG=${1:-/tmp/temp.log}
LIMIT=${TEMP_LIMIT:-88}
: >"$LOG"
while true; do
  T=$(cpu_temp)
  echo "$(date +%T) $T" >>"$LOG"
  if [ "$T" -ge "$LIMIT" ]; then
    echo "$(date +%T) WATCHDOG STOP (${T}C >= ${LIMIT}C)" >>"$LOG"
    pkill -f "gz sim"
    pkill -f move_group
    pkill -f ros2_control_node
    pkill -f robot_state_publisher
    pkill -f "ros2 launch"
  fi
  sleep 1
done

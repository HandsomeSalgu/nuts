#!/bin/bash
# GUI 없이 공장 월드 + 전체 로봇을 돌리고 foxglove_bridge(:8765)로 내보낸다. 온도 감시(temp_watch.sh)도 같이 켠다.
#   foxglove.sh start [world]   기본 factory.sdf (robot_description/worlds/)
#   foxglove.sh stop | status
# 회사 PC Lichtblick: Open connection -> Foxglove WebSocket -> ws://<시뮬 PC>:8765
source "$(dirname "$0")/common.sh"
ros_env
SH=$(ros2 pkg prefix --share robot_description)

case "$1" in
stop)
  systemctl --user stop gzfox gzfoxbridge 2>/dev/null
  sleep 2
  pkill -f "gz sim"
  pkill -f temp_watch.sh
  echo "stopped (cpu $(cpu_temp)C)"
  exit
  ;;
status)
  for u in gzfox gzfoxbridge; do echo "$u: $(systemctl --user is-active $u)"; done
  echo "cpu $(cpu_temp)C  gz cpu $(ps -C ruby,gz -o %cpu= --sort=-%cpu | head -2 | awk '{s+=$1} END {print s}')%  bridge cpu $(ps -C foxglove_bridge -o %cpu= | head -1)%"
  exit
  ;;
start) ;;
*)
  echo "usage: $0 start [world] | stop | status"
  exit 1
  ;;
esac

pgrep -f "gz sim" >/dev/null && {
  echo "시뮬레이터가 이미 실행 중 (foxglove.sh stop / stream.sh stop)"
  exit 1
}
W=$SH/worlds/${2:-factory.sdf}
for u in gzfox gzfoxbridge; do systemctl --user reset-failed $u 2>/dev/null; done
systemd-run --user --unit=gzfox --collect -q bash -c \
  "source /opt/ros/jazzy/setup.bash && source $ROS_WS/install/setup.bash && \
   exec ros2 launch robot_gazebo gazebo.launch.py world:=$W > /tmp/fox_gz.log 2>&1"
for _ in $(seq 60); do
  sleep 1
  ros2 topic list 2>/dev/null | grep -q /cmd_vel && break
done
# 원격(Tailscale 중계, 지연 ~200ms)으로 고빈도 토픽을 다 보내면 대기열이 넘쳐 끊긴다
# -> 3D 표시에 필요한 토픽만 보내고 (/joint_states 약 440Hz는 제외, 3D는 /tf로 충분) 전송 버퍼를 늘린다
cat >/tmp/foxglove_params.yaml <<'YAML'
foxglove_bridge:
  ros__parameters:
    port: 8765
    address: 0.0.0.0
    use_sim_time: true
    send_buffer_limit: 50000000
    message_backlog_size: 20000
    use_compression: true
    topic_whitelist: ['^/clock$', '^/tf$', '^/tf_static$', '^/robot_description$', '^/odom$']
YAML
systemd-run --user --unit=gzfoxbridge --collect -q bash -c \
  "source /opt/ros/jazzy/setup.bash && source $ROS_WS/install/setup.bash && \
   exec ros2 run foxglove_bridge foxglove_bridge --ros-args --params-file /tmp/foxglove_params.yaml \
   > /tmp/fox_bridge.log 2>&1"
pgrep -f temp_watch.sh >/dev/null || (setsid nohup "$TOOLS_DIR/temp_watch.sh" >/dev/null 2>&1 &)
sleep 3
echo "foxglove: ws://$(sim_host):8765  (world $(basename "$W"))  cpu $(cpu_temp)C  온도 기록 /tmp/temp.log"
echo "로봇 움직이기: $TOOLS_DIR/demo_motion.sh"

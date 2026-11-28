#!/bin/bash
# 관절 슬라이더 확인: robot_state_publisher + joint_state_publisher_gui + foxglove_bridge
# Gazebo 없이 모델만 띄운다. 슬라이더 창은 노트북 GNOME 화면(:0, RDP로 접속), 3D는 회사 PC Lichtblick.
#   jsp_check.sh start [robot|arm]   /   jsp_check.sh stop
source "$(dirname "$0")/common.sh"
ros_env
U="jsprsp jspgui jspbridge"
if [ "$1" = stop ]; then
  # shellcheck disable=SC2086
  systemctl --user stop $U 2>/dev/null
  echo stopped
  exit
fi
[ "$1" = start ] || {
  echo "usage: $0 start [robot|arm] | stop"
  exit 1
}
pgrep -f "gz sim" >/dev/null && {
  echo "Gazebo 실행 중 -> foxglove.sh stop 먼저"
  exit 1
}
SH=$(ros2 pkg prefix --share robot_description)
F=robot.urdf.xacro
[ "$2" = arm ] && F=so101_arm_standalone.urdf.xacro
xacro "$SH/urdf/$F" >/tmp/jsp.urdf || exit 1
python3 - <<'PY'
import yaml
urdf = open("/tmp/jsp.urdf").read()
yaml.safe_dump({"robot_state_publisher": {"ros__parameters": {"robot_description": urdf, "publish_frequency": 50.0}}}, open("/tmp/jsp_rsp.yaml", "w"))
yaml.safe_dump({"foxglove_bridge": {"ros__parameters": {"port": 8765, "address": "0.0.0.0", "send_buffer_limit": 50000000,
    "message_backlog_size": 20000, "use_compression": True,
    "topic_whitelist": ["^/tf$", "^/tf_static$", "^/robot_description$", "^/joint_states$"]}}}, open("/tmp/jsp_bridge.yaml", "w"))
PY
XA=$(ls /run/user/"$(id -u)"/.mutter-Xwaylandauth.* 2>/dev/null | head -1)
for u in $U; do systemctl --user reset-failed "$u" 2>/dev/null; done
run() { systemd-run --user --unit="$1" --collect -q bash -c "source /opt/ros/jazzy/setup.bash && source $ROS_WS/install/setup.bash && exec $2 > /tmp/$1.log 2>&1"; }
run jsprsp "ros2 run robot_state_publisher robot_state_publisher --ros-args --params-file /tmp/jsp_rsp.yaml"
run jspgui "env DISPLAY=:0 XAUTHORITY=$XA QT_QPA_PLATFORM=xcb ros2 run joint_state_publisher_gui joint_state_publisher_gui"
run jspbridge "ros2 run foxglove_bridge foxglove_bridge --ros-args --params-file /tmp/jsp_bridge.yaml"
sleep 4
for u in $U; do echo "$u: $(systemctl --user is-active "$u")"; done
echo "Lichtblick: ws://$(sim_host):8765 / 슬라이더: RDP로 노트북 화면"

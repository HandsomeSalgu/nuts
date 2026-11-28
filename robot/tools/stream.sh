#!/bin/bash
# GUI 없이 공장 월드를 돌리고 카메라 화면을 실시간 송출한다.
#   stream.sh start [WxH] [Hz]   기본 640x360, 5 Hz -> 브라우저 http://<시뮬 PC>:9090
#   stream.sh stop
#   stream.sh status
# 9090 포트를 쓰므로 송출 중에는 rosbridge를 같이 켤 수 없다.
source "$(dirname "$0")/common.sh"
ros_env
SH=$(ros2 pkg prefix --share robot_description)
HOST=$(sim_host) PORT=9090

case "$1" in
stop)
    systemctl --user stop gzstream gzstreamweb 2>/dev/null; sleep 2; pkill -f "gz sim"
    echo "stopped (temp $(cpu_temp)C)"; exit ;;
status)
    for u in gzstream gzstreamweb; do echo "$u: $(systemctl --user is-active $u)"; done
    echo "temp $(cpu_temp)C  gz cpu $(ps -C ruby,gz -o %cpu= --sort=-%cpu | head -2 | awk '{s+=$1} END {print s}')%"
    exit ;;
start) ;;
*) echo "usage: $0 start [WxH] [Hz] | stop | status"; exit 1 ;;
esac

pgrep -f "gz sim" >/dev/null && { echo "시뮬레이터가 이미 실행 중 (stream.sh stop / foxglove.sh stop)"; exit 1; }
RES=${2:-640x360} HZ=${3:-5}
W=/tmp/factory_stream.sdf
python3 - $SH/worlds/factory_capture.sdf $W ${RES%x*} ${RES#*x} $HZ <<'PY'
import re, sys
src, dst, w, h, hz = sys.argv[1:]
s = open(src).read()
s, n1 = re.subn(r"\s*<save enabled=\"true\">.*?</save>", "", s)
s, n2 = re.subn(r"<width>\d+</width><height>\d+</height>", f"<width>{w}</width><height>{h}</height>", s)
s, n3 = re.subn(r"(<sensor name=\"capture\" type=\"camera\">\s*)<update_rate>[^<]*</update_rate>",
                rf"\1<update_rate>{hz}</update_rate>", s)
assert (n1, n2, n3) == (1, 1, 1), (n1, n2, n3)
open(dst, "w").write(s)
PY

for u in gzstream gzstreamweb; do systemctl --user reset-failed $u 2>/dev/null; done
# render 그룹 권한이 있는 사용자 서비스로 띄워야 GPU로 렌더링한다
systemd-run --user --unit=gzstream --collect -q bash -c \
  "source /opt/ros/jazzy/setup.bash && source $ROS_WS/install/setup.bash && \
   exec ros2 launch robot_gazebo gazebo.launch.py world:=$W gz_extra:=--headless-rendering \
   > /tmp/stream_gz.log 2>&1"
for i in $(seq 60); do sleep 1; ros2 topic list 2>/dev/null | grep -q /cmd_vel && break; done
systemd-run --user --unit=gzstreamweb --collect -q bash -c \
  "source /opt/ros/jazzy/setup.bash; \
   ros2 run ros_gz_bridge parameter_bridge /capture_camera/image@sensor_msgs/msg/Image[gz.msgs.Image & \
   exec python3 $TOOLS_DIR/stream_server.py /capture_camera/image $HOST $PORT > /tmp/stream_web.log 2>&1"
sleep 3
echo "streaming: http://$HOST:$PORT/  ($RES, ${HZ}Hz)  temp $(cpu_temp)C"
echo "주행/팔 명령은 그대로 사용: $TOOLS_DIR/demo_motion.sh"

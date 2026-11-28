#!/bin/bash
# 화면 없이 공장 월드 데모를 카메라로 녹화해 /tmp/factory_demo.mp4 로 만든다.
# 시뮬레이터는 systemd 사용자 서비스로 띄운다 (render 그룹 권한 -> GPU 렌더링). 85°C 이상이면 중단.
source "$(dirname "$0")/common.sh"
ros_env
SH=$(ros2 pkg prefix --share robot_description)
FR=/tmp/gz_capture

pgrep -f "gz sim" >/dev/null && { echo "시뮬레이터가 이미 실행 중"; exit 1; }
rm -rf $FR /tmp/factory_demo.mp4; mkdir -p $FR
systemctl --user reset-failed gzcap 2>/dev/null
systemd-run --user --unit=gzcap --collect -q bash -c \
  "source /opt/ros/jazzy/setup.bash && source $ROS_WS/install/setup.bash && \
   exec ros2 launch robot_gazebo gazebo.launch.py world:=$SH/worlds/factory_capture.sdf \
   gz_extra:=--headless-rendering > /tmp/capture_gz.log 2>&1"

( peak=0; while systemctl --user is-active -q gzcap; do T=$(cpu_temp); [ $T -gt $peak ] && peak=$T && echo $peak > /tmp/capture_peak
  if [ $T -ge 85 ]; then echo "OVERHEAT ${T}C"; systemctl --user stop gzcap; fi; sleep 3; done ) &
WD=$!

for i in $(seq 60); do sleep 1; ros2 topic list 2>/dev/null | grep -q /cmd_vel && break; done
# Gazebo 카메라는 구독자가 있을 때만 렌더링한다 (save만으로는 안 됨) -> 녹화 동안 구독 유지
gz topic -e -t /capture_camera/image > /dev/null 2>&1 &
SUB=$!
sleep 5
echo "frames before demo: $(ls $FR | wc -l)  temp=$(cpu_temp)C"
"$TOOLS_DIR/demo_motion.sh" | grep -v DEMO_DONE
sleep 2
echo "rtf: $(timeout 5 gz topic -e -t /stats -n 1 | grep -oP 'real_time_factor: \K[0-9.]+' | cut -c1-5)  cpu: $(ps -C ruby,gz -o %cpu= --sort=-%cpu | head -2 | awk '{s+=$1} END {print s}')%"
kill $SUB 2>/dev/null
systemctl --user stop gzcap; sleep 3; pkill -f "gz sim"; wait $WD 2>/dev/null
echo "frames: $(ls $FR | wc -l)  peak=$(cat /tmp/capture_peak 2>/dev/null)C"
grep -iE "egl|render.*(error|fail)|failed to" /tmp/capture_gz.log | head -3

python3 - $FR /tmp/factory_demo.mp4 <<'PY'
import glob, re, sys, cv2
# 파일 이름이 capture_<번호>.png 라 문자열 정렬하면 순서가 섞인다 -> 번호로 정렬
frames = sorted(glob.glob(sys.argv[1] + "/*.png"), key=lambda f: int(re.search(r"_(\d+)\.png$", f).group(1)))
if not frames:
    sys.exit("no frames")
h, w = cv2.imread(frames[0]).shape[:2]
out = cv2.VideoWriter(sys.argv[2], cv2.VideoWriter_fourcc(*"mp4v"), 10, (w, h))
for f in frames:
    out.write(cv2.imread(f))
out.release()
print(f"video: {len(frames)} frames {w}x{h} -> {sys.argv[2]}")
PY
ls -l /tmp/factory_demo.mp4 2>/dev/null | awk '{print $5" bytes"}'
echo CAPTURE_FIN

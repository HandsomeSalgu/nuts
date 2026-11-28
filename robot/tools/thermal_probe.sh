#!/bin/bash
# 과열 원인 진단: 기준(대기 60 s) -> 화면 없이 공장 월드 실행 최대 300 s.
# 5 s마다 CPU 온도, 순간 CPU 상위 3개, CPU 클럭(평균/최대), 팬, AC 전원 기록. 85°C면 중단.
# 결과: /tmp/thermal_probe.log
source "$(dirname "$0")/common.sh"
ros_env
SH=$(ros2 pkg prefix --share robot_description)
L=/tmp/thermal_probe.log; : > $L
fan() {
  local f; f=$(cat /sys/class/hwmon/hwmon*/fan*_input 2>/dev/null | tr '\n' '/')
  echo "${f:-n/a}"
}
freq() { awk '{s+=$1; if ($1>m) m=$1; n++} END {printf "%d/%d", s/n/1000, m/1000}' /sys/devices/system/cpu/cpu*/cpufreq/scaling_cur_freq; }
rtf() { [ "$1" = sim ] && timeout 3 gz topic -e -t /stats -n 1 2>/dev/null | grep -oP "real_time_factor: \K[0-9.]+" | cut -c1-5; }
ac() { cat /sys/class/power_supply/A*/online 2>/dev/null | head -1; }
tops() { top -b -n2 -d1 -o %CPU | awk '/^top -/{n++} n==2 && /^ *[0-9]+ /{printf "%s:%s ", $12, $9; if (++k==3) exit}'; }
row() { echo "$(date +%T) [$1] temp=$(cpu_temp)C freq(avg/max MHz)=$(freq) fan=$(fan) ac=$(ac) rtf=$(rtf $1) top: $(tops)" >> $L; }

echo "== idle baseline" >> $L
for i in $(seq 12); do row idle; sleep 4; done

echo "== sim start" >> $L
systemctl --user reset-failed gzprobe 2>/dev/null
systemd-run --user --unit=gzprobe --collect -q bash -c \
  "source /opt/ros/jazzy/setup.bash && source $ROS_WS/install/setup.bash && \
   exec ros2 launch robot_gazebo gazebo.launch.py world:=$SH/worlds/factory.sdf > /tmp/probe_gz.log 2>&1"
t0=$(date +%s)
while [ $(( $(date +%s) - t0 )) -lt 300 ]; do
  row sim; sleep 3
  if [ "$(cpu_temp)" -ge 85 ]; then echo "STOP at $(cpu_temp)C after $(( $(date +%s) - t0 )) s" >> $L; break; fi
done
systemctl --user stop gzprobe; sleep 3; pkill -f "gz sim"
echo "== cooldown" >> $L
for i in $(seq 6); do row cool; sleep 4; done
echo PROBE_DONE >> $L

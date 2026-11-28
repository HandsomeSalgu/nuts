# robot/tools 공용 함수. 다른 스크립트에서 source 한다 (직접 실행하지 않음).
# shellcheck shell=bash

TOOLS_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROS_WS=${ROS_WS:-$HOME/ros2_ws}

ros_env() {
  # shellcheck disable=SC1090,SC1091
  source /opt/ros/jazzy/setup.bash && source "$ROS_WS/install/setup.bash"
}

# CPU 코어 온도 [°C].
# thermal_zone 은 집 노트북에서 메인보드(acpitz) 하나뿐이라 CPU보다 20°C 넘게 낮게 나온다 (10/28 확인).
# k10temp(AMD) / coretemp(Intel) 을 먼저 보고, 없을 때만 thermal_zone 최댓값을 쓴다.
cpu_temp() {
  local d
  for d in /sys/class/hwmon/hwmon*; do
    case $(cat "$d/name") in
      k10temp | coretemp) echo $(($(cat "$d/temp1_input") / 1000)); return ;;
    esac
  done
  echo $(($(cat /sys/class/thermal/thermal_zone*/temp | sort -n | tail -1) / 1000))
}

# 원격 접속 주소: SIM_HOST > Tailscale IP > 첫 번째 IP
sim_host() {
  local h
  h=$(tailscale ip -4 2>/dev/null | head -1)
  echo "${SIM_HOST:-${h:-$(hostname -I | awk '{print $1}')}}"
}

#!/bin/bash
# CPU 클럭 제한 (재부팅하면 원래대로 돌아감)
# 사용: cpu_limit.sh noboost | <MHz> | restore | show
# sudo -n 을 쓰므로 sudo 암호가 캐시돼 있어야 한다 (먼저 sudo -v)
set -e
C=/sys/devices/system/cpu
HWMAX=$(cat $C/cpu0/cpufreq/cpuinfo_max_freq)
setmax() { for f in $C/cpu*/cpufreq/scaling_max_freq; do echo "$1" | sudo -n tee "$f" >/dev/null; done; }
case "$1" in
  noboost) echo 0 | sudo -n tee $C/cpufreq/boost >/dev/null; setmax "$HWMAX" ;;
  restore) echo 1 | sudo -n tee $C/cpufreq/boost >/dev/null; setmax "$HWMAX" ;;
  show) ;;
  ''|*[!0-9]*) echo "usage: $0 noboost|<MHz>|restore|show"; exit 1 ;;
  *) echo 1 | sudo -n tee $C/cpufreq/boost >/dev/null; setmax $(( $1 * 1000 )) ;;
esac
echo "boost=$(cat $C/cpufreq/boost) scaling_max=$(( $(cat $C/cpu0/cpufreq/scaling_max_freq) / 1000 ))MHz"

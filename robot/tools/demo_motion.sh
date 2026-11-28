#!/bin/bash
# 시연용 동작: 너트 설비(station_2) 쪽으로 약 0.8 m 주행 -> 팔 뻗기 -> 그리퍼 열고 닫기 -> 접기
# 시뮬레이터(foxglove.sh, stream.sh 등)가 떠 있어야 한다.
source "$(dirname "$0")/common.sh"
ros_env
arm() { ros2 topic pub -w 1 --times 2 /so101/$1/cmd_pos std_msgs/msg/Float64 "{data: $2}" >/dev/null; }
echo "1) 주행 0.2 m/s x 4 s (팔을 뻗어도 설비에 닿지 않는 거리)"
timeout 4 ros2 topic pub -r 10 /cmd_vel geometry_msgs/msg/Twist "{linear: {x: 0.2}}" >/dev/null
ros2 topic pub --times 3 /cmd_vel geometry_msgs/msg/Twist "{}" >/dev/null
sleep 1
echo "2) 팔 뻗기"
arm shoulder_lift 0.6; arm elbow_flex -0.4; arm wrist_flex 0.6; sleep 3
echo "3) 그리퍼 열기/닫기"
arm gripper 1.2; sleep 2; arm gripper 0.0; sleep 2
echo "4) 손목 돌리기"
arm wrist_roll 1.5; sleep 2; arm wrist_roll 0.0; sleep 2
echo "5) 접기"
arm wrist_flex 0.0; arm elbow_flex 0.0; arm shoulder_lift 0.0; sleep 2
echo "odom x = $(timeout 5 ros2 topic echo --once /odom --field pose.pose.position.x 2>/dev/null | head -1)"
echo DEMO_DONE

#!/bin/bash
# 전체 로봇 + 공장 월드 검증 (집 PC). 88°C 이상이면 즉시 정지.
source "$(dirname "$0")/common.sh"
source /opt/ros/jazzy/setup.bash
cd "$ROS_WS" && colcon build --symlink-install --packages-select robot_description 2>&1 | tail -1
source install/setup.bash
SH=$(ros2 pkg prefix --share robot_description)
xacro $SH/urdf/robot.urdf.xacro > /tmp/robot.urdf && check_urdf /tmp/robot.urdf | grep -E "robot name|Successfully|Error"
echo "links=$(grep -c '<link ' /tmp/robot.urdf) joints=$(grep -c '<joint ' /tmp/robot.urdf)"
gz sdf -k $SH/worlds/factory.sdf 2>&1 | tail -1

pose() { timeout 5 gz topic -e -t /world/factory/pose/info -n 1 | python3 -c "
import sys, re
t = sys.stdin.read()
for name in sys.argv[1:]:
    m = re.search(r'name: \"' + name + r'\".*?position \{(.*?)\}', t, re.S)
    g = lambda k: float((re.search(k + r': (\S+)', m.group(1)) or [0, 0])[1]) if m else float('nan')
    print(f'{name}=({g(\"x\"):.3f},{g(\"y\"):.3f},{g(\"z\"):.3f})', end='  ')
print()" "$@"; }

setsid nohup ros2 launch robot_gazebo gazebo.launch.py world:=$SH/worlds/factory.sdf > /tmp/robot_gz.log 2>&1 &
LP=$!
( peak=0; while kill -0 $LP 2>/dev/null; do T=$(cpu_temp); [ $T -gt $peak ] && peak=$T && echo $peak > /tmp/robot_peak
  [ $T -ge 88 ] && { echo "OVERHEAT $T"; pkill -f "gz sim"; }; sleep 2; done ) &
for i in $(seq 40); do sleep 1; ros2 topic list 2>/dev/null | grep -q /cmd_vel && break; done
sleep 5
echo "models: $(gz model --list 2>/dev/null | grep -- '- ' | tr -d ' -' | tr '\n' ' ')"
echo -n "t0   "; pose mobile_manipulator screwdriver torque_wrench
ros2 topic pub -w 1 --times 3 /so101/elbow_flex/cmd_pos std_msgs/msg/Float64 "{data: 0.5}" >/dev/null
timeout 3 ros2 topic pub -r 10 /cmd_vel geometry_msgs/msg/Twist "{linear: {x: 0.2}}" >/dev/null
ros2 topic pub --times 3 /cmd_vel geometry_msgs/msg/Twist "{}" >/dev/null
sleep 3
echo -n "t1   "; pose mobile_manipulator screwdriver torque_wrench
echo "odom x: $(timeout 5 ros2 topic echo --once /odom --field pose.pose.position.x 2>/dev/null | head -1)"
echo "elbow: $(timeout 5 ros2 topic echo --once /joint_states 2>/dev/null | python3 -c "import sys,yaml; m=yaml.safe_load(sys.stdin.read().split(chr(45)*3)[0]); print(round(dict(zip(m['name'],m['position']))['elbow_flex'],3))")"
sleep 20
echo "rtf: $(timeout 5 gz topic -e -t /stats -n 1 | grep -oP 'real_time_factor: \K[0-9.]+')  cpu=$(ps -C ruby,gz -o %cpu= --sort=-%cpu | head -1)%  peak=$(cat /tmp/robot_peak)C"
kill -INT -$LP 2>/dev/null; sleep 3; pkill -f "gz sim"; pkill -f robot_state_publisher; pkill -f parameter_bridge; wait 2>/dev/null
grep -iE "\[ERROR\]|error:" /tmp/robot_gz.log | grep -v "exit code -15\|exit code -2" | head -3
echo ROBOT_TEST_FIN

cmake_minimum_required(VERSION 3.8)
project(mm_connectivity)

find_package(ament_cmake REQUIRED)

install(DIRECTORY config
  DESTINATION share/${PROJECT_NAME})
# recorder.py 는 옆에 둔 recorder_core.py, joint_target_relay.py 는 joint_target_core.py 를 불러온다.
# 조종 입구(joint_target_relay, servo_to_joint_target)는 시뮬·실물 공용
# mqtt_bridge.py 는 mission_core·mission_link·mission_stub 을 불러온다. mission_core·mission_link 는
# 시뮬 robot_isaac/sim_mission.py 도 이 폴더(lib/mm_connectivity)에서 불러온다.
# 원격 조작 서버 경로는 teleop_core 를 불러온다
install(PROGRAMS nodes/recorder.py nodes/joint_target_relay.py nodes/servo_to_joint_target.py
  nodes/mqtt_bridge.py
  DESTINATION lib/${PROJECT_NAME})
install(FILES nodes/recorder_core.py nodes/joint_target_core.py
  nodes/mission_core.py nodes/mission_link.py nodes/mission_stub.py nodes/teleop_core.py
  DESTINATION lib/${PROJECT_NAME})

ament_package()

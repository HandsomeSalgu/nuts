cmake_minimum_required(VERSION 3.8)
project(robot_isaac)

find_package(ament_cmake REQUIRED)

install(DIRECTORY isaac launch config maps
  DESTINATION share/${PROJECT_NAME})
# world_markers.py 는 ros2 run 으로 실행하고, 옆에 둔 sdf_world.py 를 불러온다
# auto_demo.py 는 옆에 둔 demo_core.py 를 불러온다. sim_mission.py 의 지시 처리 코어(mission_core)와
# MQTT 연결(mission_link)은 실물 mqtt_bridge 와 공용이라 mm_connectivity 에 있다
# 조종 입구(joint_target_relay, servo_to_joint_target)는 실물과 공용이라 mm_connectivity 에 있다
install(PROGRAMS isaac/world_markers.py isaac/wheel_odom.py isaac/scan_crop.py isaac/sim_mission.py
  isaac/auto_demo.py
  DESTINATION lib/${PROJECT_NAME})
install(FILES isaac/sdf_world.py isaac/demo_core.py
  DESTINATION lib/${PROJECT_NAME})
install(DIRECTORY scripts/
  DESTINATION share/${PROJECT_NAME}/scripts
  USE_SOURCE_PERMISSIONS)

ament_package()

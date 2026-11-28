cmake_minimum_required(VERSION 3.8)
project(robot_moveit_config)

find_package(ament_cmake REQUIRED)

install(DIRECTORY config launch
  DESTINATION share/${PROJECT_NAME})

install(PROGRAMS scripts/plan_check.py scripts/reach_check.py scripts/reach_demo.py
  scripts/layout_check.py
  scripts/ee_goal_server.py scripts/ee_goal.py scripts/ee_jog.py
  scripts/ee_servo_jog.py scripts/ee_twist_to_joint.py
  DESTINATION lib/${PROJECT_NAME})

ament_package()

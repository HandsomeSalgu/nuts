cmake_minimum_required(VERSION 3.8)
project(mm_teleop)

find_package(ament_cmake REQUIRED)

install(DIRECTORY config
  DESTINATION share/${PROJECT_NAME})

# teleop_node.py 는 옆에 둔 teleop_session.py, teleop_deadman.py, teleop_motion.py, teleop_ik.py,
# teleop_point.py, teleop_power.py 를, touch_target.py 는 touch_locate.py 를, teleop_keyboard.py 는 keyboard_jog.py 를
# 불러온다 (mm_connectivity 와 같은 방식)
install(PROGRAMS nodes/teleop_node.py nodes/teleop_keyboard.py nodes/touch_target.py
  DESTINATION lib/${PROJECT_NAME})
install(FILES nodes/teleop_session.py nodes/teleop_deadman.py nodes/teleop_motion.py
  nodes/teleop_ik.py nodes/teleop_point.py nodes/touch_locate.py nodes/keyboard_jog.py
  nodes/teleop_power.py
  DESTINATION lib/${PROJECT_NAME})

ament_package()

cmake_minimum_required(VERSION 3.8)
project(mm_drivers)

find_package(ament_cmake REQUIRED)

# 실행 노드는 옆에 둔 순수 모듈(*_core.py, mcu_*.py)을 불러온다
install(PROGRAMS nodes/d2_driver.py nodes/scan_nearest.py
  nodes/base_bridge.py nodes/fake_base_mcu.py nodes/base_teleop_key.py
  nodes/mjpeg_camera.py
  DESTINATION lib/${PROJECT_NAME})
install(FILES nodes/d2_core.py nodes/base_core.py nodes/mcu_frame.py nodes/mcu_messages.py
  nodes/mjpeg_core.py
  DESTINATION lib/${PROJECT_NAME})

ament_package()

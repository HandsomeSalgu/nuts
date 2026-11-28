cmake_minimum_required(VERSION 3.8)
project(mm_bringup)

find_package(ament_cmake REQUIRED)

install(DIRECTORY launch config
  DESTINATION share/${PROJECT_NAME})
# 주행 목표 도구. nav_target.py 는 옆에 둔 nav_targets_core.py 를 불러온다
install(PROGRAMS scripts/nav_target.py
  DESTINATION lib/${PROJECT_NAME})
install(FILES scripts/nav_targets_core.py
  DESTINATION lib/${PROJECT_NAME})

ament_package()

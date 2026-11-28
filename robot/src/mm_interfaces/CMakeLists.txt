cmake_minimum_required(VERSION 3.8)
project(mm_interfaces)

find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(geometry_msgs REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "action/MoveEndEffector.action"
  "srv/StartEpisode.srv"
  "srv/StopEpisode.srv"
  "msg/TeleopCommand.msg"
  "msg/TeleopState.msg"
  "srv/TeleopStart.srv"
  "srv/TeleopEnd.srv"
  "srv/TeleopLocate.srv"
  "msg/TeleopAim.msg"
  "msg/BaseStatus.msg"
  DEPENDENCIES geometry_msgs
)

ament_export_dependencies(rosidl_default_runtime)
ament_package()

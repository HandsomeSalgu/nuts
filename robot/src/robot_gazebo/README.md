# robot_gazebo

모바일 매니퓰레이터의 Gazebo(Harmonic) 플러그인 xacro와 실행 파일. **시뮬 전용**이라 실기(Pi)에는 설치하지 않는다.
로봇 모델·메쉬·월드는 [robot_description](../robot_description/README.md)을 그대로 쓰고, 여기에는 Gazebo에만 필요한 것만 둔다.

| 파일 | 내용 |
| --- | --- |
| `urdf/robot.gazebo.urdf.xacro` | 전체 모델(`robot_description/urdf/robot.urdf.xacro`) + 팔·차체 플러그인 (팔은 관절별 `cmd_pos` 토픽) |
| `urdf/robot.ros2_control.gazebo.urdf.xacro` | 전체 모델 + ros2_control(`gz_ros2_control/GazeboSimSystem`) + 차동 구동 (팔은 MoveIt 제어기) |
| `urdf/so101_arm_standalone.gazebo.urdf.xacro` | 팔 단독 모델(world 고정) + 팔 플러그인 |
| `urdf/so101_arm.gazebo.xacro` | 팔: 관절 상태 발행 + 관절별 위치 제어 (속도 명령 방식, 게인은 미검증 값) |
| `urdf/base.gazebo.xacro` | 차체: 차동 구동 (`/cmd_vel` 입력, `/odom` 출력) |
| `urdf/sensors.gazebo.xacro` | LiDAR: CygLiDAR D1 2D 모드 (`gpu_lidar`, 120°, 0.2~8 m, 15 Hz → `/scan`) |
| `launch/gazebo.launch.py` | Gazebo 실행 + 모델 스폰 + ROS 2 브리지 (`model:=robot|arm|ros2_control`) |
| `launch/moveit_gazebo.launch.py` | Gazebo(`model:=ros2_control`) + 제어기 + move_group: MoveIt 궤적으로 Gazebo 팔을 움직인다 |

## 실행

ROS 2 Jazzy + Gazebo Harmonic 기준.

```bash
cd robot && colcon build --symlink-install --packages-select robot_description robot_gazebo
source install/setup.bash

ros2 launch robot_gazebo gazebo.launch.py       # Gazebo 전체 로봇, 화면 없이
ros2 launch robot_gazebo gazebo.launch.py world:=$(ros2 pkg prefix --share robot_description)/worlds/factory.sdf
#   옵션: model:=arm, gui:=true, rosbridge:=true

ros2 topic pub --once /so101/elbow_flex/cmd_pos std_msgs/msg/Float64 "{data: 0.5}"
ros2 topic echo --once /joint_states
ros2 topic pub -r 10 /cmd_vel geometry_msgs/msg/Twist "{linear: {x: 0.2}}"   # 차체 주행, /odom
```

### MoveIt으로 Gazebo 팔 움직이기

```bash
sudo apt install ros-jazzy-gz-ros2-control   # 처음 한 번
ros2 launch robot_gazebo moveit_gazebo.launch.py              # foxglove:=true 면 :8765
ros2 run robot_moveit_config plan_check.py plan
ros2 run robot_moveit_config reach_demo.py --touch 3
```

- 하드웨어만 mock 대신 Gazebo이고, 제어기(`ros2_controllers.yaml`)·move_group 설정은 `robot_moveit_config/demo.launch.py`와 같다.
  controller_manager는 Gazebo 안에서 돌므로 `ros2_control_node`는 띄우지 않는다.
- 이 모드에는 `/so101/<관절>/cmd_pos`가 없다. `robot/tools`의 `demo_motion.sh`·`robot_test.sh`·`step.py`는 `gazebo.launch.py`(cmd_pos 모드)용이다.
- 바퀴는 ros2_control에서 상태만 읽고, 구동은 차동 구동 플러그인(`/cmd_vel`)이 한다.
- 확인 (10/28, 집 시뮬 PC): 제어기 3개 active, `plan_check.py plan` 9/9, `reach_demo.py --touch 3` 완료, `/cmd_vel` 주행.
  궤적 끝 관절 오차는 1e-9 rad 이하였다. gz_ros2_control 위치 명령이 관절을 거의 이상적으로 따라가게 하는 방식이라
  나오는 값이고, 실물 서보 응답을 흉내 낸 것은 아니다 (실측 전 게인 조정 안 함, `Docs/SIMULATOR.md` 6장).

### LiDAR

```bash
ros2 launch robot_gazebo gazebo.launch.py world:=$(ros2 pkg prefix --share robot_description)/worlds/factory.sdf
ros2 topic hz /scan                 # 약 15 Hz
ros2 topic echo --once /scan --field ranges | head
```

- 실제 센서(CygLiDAR D1)의 2D 모드에 맞췄다: 수평 120°(±60°), 0.75° 간격 161점, 0.2~8 m, 15 Hz. 360° 라이다를 쓰면 SLAM·Nav2 튜닝(-131) 결과가 실물과 달라진다.
- 잡음 표준편차 0.01 m는 ⚠️ 가정 (사양은 거리의 1%).
- `gpu_lidar`는 렌더링 센서라 월드에 `gz-sim-sensors-system`이 있어야 하고(`factory.sdf`에 있음, `so101_light.sdf`에는 없음),
  화면 없이 실행하면 `--headless-rendering`이 필요하다. `gazebo.launch.py`가 월드에 센서 시스템이 있으면 자동으로 붙인다 (render 그룹 권한 필요).
- MoveIt 모드(`moveit_gazebo.launch.py`)도 같은 모델이라 `/scan`이 나온다.

### 성능

검증 (집 시뮬레이터 PC, 노트북 CPU): 공장 월드 + 전체 로봇에서 실시간 0.995배, CPU 49%, 최고 55°C.
0.2 m/s 3초 주행 시 실제 이동 약 0.68 m, 오도메트리 0.63 m (차이 원인 미확인).
(55°C는 메인보드 온도다. CPU 온도는 아래 -77 측정부터)

-77 측정 (10/29, 집 시뮬레이터 PC, 부스트 끔, `robot/tools/thermal_probe.sh`): 공장 월드 + 전체 로봇 + LiDAR, 화면 없이 300 s.

| 항목 | 결과 | 기준 |
| --- | --- | --- |
| `/scan` | 15.1 Hz, `lidar_link`, ±60°, 161점, 0.2~8 m | 토픽 출력 |
| 실시간 배율 | 평균 0.999, 최저 0.987 (팔 제어 수정 후 0a6e886: 평균 0.9997, 최저 0.997) | 0.8 이상 |
| CPU 온도 (k10temp) | 최고 47°C, 대기 33°C (수정 후: 최고 48°C, 대기 34°C) | 85°C 미만 |

- LiDAR 없을 때(10/28, 부스트 끔) 0.999배, 47°C와 같아서 LiDAR로 늘어난 부하는 측정되지 않았다.
- **명령 없이 차체가 미끄러지던 문제 (수정)**: `model:=robot`(cmd_pos)에서 60 s에 약 0.41 m, 오도메트리는 0이었다. develop(1192cd5)에서도 같았다.
  원인은 팔 관절 위치 제어기(토크 방식)가 가벼운 손목·그리퍼에서 발산해 생기는 떨림이었다. 그 반동이 마찰 0인 캐스터 위의 차체를 밀었다.
  ros2_control 모드에서는 생기지 않았다. 제어기를 속도 명령 방식으로 바꾸고, 관절 속도 상한을 STS3215 C018 사양(4.7 rad/s)으로 낮췄다 (`urdf/so101_arm.gazebo.xacro` 주석).
  수정 후 (`demo_motion.sh`, 10/29): 명령 없이 30 s 이동 0, 0.8 m 주행 후 실제 위치 = 오도메트리, 데모 전체(주행 + 팔 동작) 후 차이 1.7 mm.
  위 "실제 0.68 m, 오도메트리 0.63 m" 차이도 이 떨림 때문이었던 것으로 보인다.

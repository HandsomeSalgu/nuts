# 로봇 RPi5

로봇 RPi5의 설정, 팔(서보 버스) 연결과 보정 기록. 팔 스크립트는 `arm/` 에 있다.
RPi에서 실행하려면 노트북에서 `scp` 로 RPi 홈 폴더에 복사한다 (보정 파일 `robot/config/arm_calibration.yaml` 도 함께).
2026-10-30 `ai/docs/compute-env.md` 에서 옮겼다.

| 항목 | 값 |
| --- | --- |
| OS | Ubuntu 24.04.5 (aarch64, 커널 6.8.0-1065-raspi. 10/29 자동 업데이트(unattended-upgrade)로 1064에서 올라감) |
| 네트워크 | 와이파이(wlan0) `192.168.0.10`. 유선(eth0)은 쓰지 않는다 |
| 저장 공간 | 28.4GB |
| 사용자 | `a201` (sudo 있음, `dialout` 그룹 추가, 11/10 `video` 그룹 추가) |

## 장치 이름 고정

`/dev/ttyACM*`, `/dev/video*` 번호는 USB 장치가 잡히는 순서를 따른다. 11/12 재부팅과 다시 꽂기 사이 10분 동안 팔 서보 어댑터와
NUCLEO 가 `ttyACM0`/`ttyACM1` 을 두 번 맞바꿨다. 번호로 열면 팔 드라이버가 바퀴 MCU 를 열 수 있으므로, udev 규칙
`robot/rpi/udev/70-robot-devices.rules` 로 이름을 고정하고 노드 설정은 이 이름만 쓴다 (`hardware-architecture.md` 4-2).

| 이름 | 장치 (USB 칩, `vendor:product`) | 고르는 기준 | 11/12 연결 |
| --- | --- | --- | --- |
| `/dev/servo_bus` | 팔 서보 어댑터 Waveshare (CH343, `1a86:55d3`) | 시리얼 번호 | USB 허브 |
| `/dev/lidar` | LiDAR CygLiDAR D2 의 USB-UART (Prolific PL2303, `067b:23a3`). 규칙 파일 주석은 D1 으로 남아 있다 (주석만 다름, 다음에 규칙을 고칠 때 같이) | 시리얼 번호 | USB 허브 |
| `/dev/base_mcu` | 차체 MCU NUCLEO #2 의 ST-LINK 가상 시리얼 (`0483:374b`) | 시리얼 번호 | Pi 직접 |
| `/dev/head_camera` | 머리 카메라 Logitech C920 PRO (`046d:08e5`) 의 영상 노드 | 제품 (시리얼 번호 없음) | Pi 직접 |

- `/dev/lidar` 를 여는 드라이버는 `robot/src/mm_drivers` 의 `d2_driver` 다 (센서는 CygLiDAR D2). PL2303 이 LiDAR 인지는
  드라이버 첫 실행 때 장치 정보 응답(펌웨어·하드웨어 버전 로그)으로 확인한다.
- `/dev/head_camera` (C920) 는 `teleop_real.launch.py head_camera:=true` 의 `mm_drivers` `mjpeg_camera` 가 연다 (-207 전에는 usb_cam).
- 손목 카메라 D405 는 규칙이 없다. realsense 드라이버가 시리얼 번호로 고른다. 11/12 에는 USB 허브의 USB 3 쪽(5 Gbps)에 있다.
- 서보 어댑터는 칩 종류가 아니라 시리얼 번호로 고른다. 리더 팔 어댑터도 같은 칩일 수 있어서다. 리더를 Pi 에 꽂으면 `ttyACM*` 만 생기고 이름은 없다.
- 세 시리얼 장치는 ModemManager 가 건드리지 않게 한다 (`ID_MM_DEVICE_IGNORE`). Pi 에서 ModemManager 가 켜져 있고, 새 포트가 생기면
  모뎀인지 살펴본다(11/12 로그). 그때 보내는 AT 명령이 서보 버스나 MCU 에 들어가지 않게 하려는 것이다.
- 11/12 웹캠을 허브 3번 포트에 꽂았을 때는 잡히지 않았다 (`device descriptor read error -110/-71`, `unable to enumerate`). Pi 에 직접 꽂자 바로 잡혔다.
  허브 3번 포트는 쓰지 않는다.

설치 (처음 한 번, 규칙을 바꾼 뒤마다). sudo 비밀번호가 필요해 사람이 한다. 팔·카메라 launch 를 띄우지 않은 때 한다:

```bash
# Pi. deploy.sh 로 배포한 뒤라 규칙 파일이 ~/mm/current 에 있다
sudo install -m 644 ~/mm/current/robot/rpi/udev/70-robot-devices.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=tty --subsystem-match=video4linux
```

확인:

```bash
ls -l /dev/servo_bus /dev/lidar /dev/base_mcu /dev/head_camera   # 각각 ttyACM*, ttyUSB*, ttyACM*, video* 를 가리킨다
ls -l /dev/serial/by-id/                                         # servo_bus 와 같은 ttyACM 이 1a86_USB_Single_Serial 이면 맞다
udevadm info -q property -n /dev/servo_bus | grep ID_MM_DEVICE_IGNORE   # ID_MM_DEVICE_IGNORE=1
```

- 다시 꽂거나 재부팅한 뒤에도 같은 이름이 같은 장치를 가리키는지 한 번 더 본다 (번호는 바뀌어도 된다).
- `deploy.sh` 는 Pi 에 설치된 규칙이 배포한 커밋의 규칙과 다르면 알려 준다 (설치는 하지 않는다).

장치를 바꾸면 (서보 어댑터, USB-UART, NUCLEO): 새 장치의 시리얼 번호로 규칙 파일을 고치고, 커밋·배포한 뒤 위 설치를 다시 한다.

```bash
udevadm info -q property -n /dev/ttyACM0 | grep -E "ID_VENDOR_ID|ID_MODEL_ID|ID_SERIAL_SHORT"   # 장치마다 ttyACM*/ttyUSB* 를 바꿔 가며
```

## 팔 스크립트 (`arm/`)

모두 RPi5의 conda `lerobot` 환경에서 `python <파일>` 로 실행한다. 포트 기본값은 `/dev/servo_bus` (위 '장치 이름 고정'), 다른 포트는 `--port`. 자세한 사용법은 각 파일 맨 위 주석에 있다.

| 파일 | 역할 | 모터 |
| --- | --- | --- |
| `scan_motor_ids.py` | 여러 baud rate로 버스를 훑어 응답하는 모터 ID와 모델을 찾는다 | 읽기만 |
| `read_motor_positions.py` | 관절 5개의 원시 위치를 0.2초마다 출력하고, 끝내면 관절별 최소/최대를 보여 준다 | 읽기만 |
| `read_motor_settings.py` | 모터에 저장된 설정(동작 모드, 잠금, 오프셋, 위치 제한, 게인, 전압 등)을 표로 출력한다 | 읽기만 |
| `calibrate_arm.py` | 기준 자세와 관절별 가동 범위를 손으로 움직여 기록하고 보정 YAML을 만든다 | 읽기만 |
| `arm_move_trial.py` | shoulder_pan(ID 1) 하나만 정한 각도만큼 움직였다 되돌리고 위치 오차를 출력한다 | **움직임** |
| `arm_keyboard_trial.py` | 키보드(q/a ~ t/g)로 관절 5개를 2°씩 움직인다 | **움직임** |
| `joint_states_deg.py` | (ROS, conda 아님) `/joint_states` 의 관절 5개를 ° 로 보여 준다. 실물 드라이버 값 확인용 (-172) | 읽기만 |
| `wrist_roll_mode_trial.py` | ID 5 의 Operating_Mode 를 바꾸고 다시 읽는다 (0 위치, 1 속도, 3 스텝) (-165) | **EEPROM 쓰기** |
| `wrist_roll_step_trial.py` | ID 5 를 스텝 모드에서 정한 바퀴 수만큼 상대 이동하고 읽은 값을 CSV 로 남긴다 (-165) | **움직임** |
| `homing_offset_trial.py` | ID 1~4 중 하나의 Homing_Offset 을 바꿔 지금 자세의 위치 값을 목표로 옮긴다 (-172 리뷰) | **EEPROM 쓰기** |

- **움직임** 표시 파일은 실행 전에 한 사람이 모터 배터리를 바로 뺄 수 있게 대기한다.
- 움직이는 스크립트는 보정 파일(`arm_calibration.yaml`)의 범위를 읽어 그 안쪽으로만 움직인다. 같은 폴더에 복사해 둔다.

## LeRobot 설치 (2026-10-28 완료)

모터 연결용이라 `[feetech]` 만 설치했다. GPU가 없으므로 torch는 CPU 빌드이고, 버전은 GPU 서버와 맞췄다.

```bash
sudo usermod -aG dialout a201          # 시리얼 포트 권한. 다시 로그인해야 적용된다
wget "https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-$(uname)-$(uname -m).sh"
bash Miniforge3-Linux-aarch64.sh -b -p ~/miniforge3
~/miniforge3/bin/conda init bash       # 다시 로그인
conda create -y -n lerobot python=3.12
conda activate lerobot
pip install --index-url https://download.pytorch.org/whl/cpu torch==2.11.0 torchvision==0.26.0
cd ~ && git clone https://github.com/huggingface/lerobot.git
cd ~/lerobot && git checkout 3991580a
pip install -e ".[feetech]"
python -c "import lerobot, rustypot, serial; print(lerobot.__version__)"
```

- torch는 CPU 전용 저장소(`whl/cpu`)에서 받는다. 지정하지 않으면 aarch64에서 CUDA용 패키지까지 받을 수 있다.
- `git clone` 이 오래 걸리면(저장소 이력이 크다) `git clone --filter=blob:none ...` 으로 필요한 파일만 받는다.
- `rustypot`(모터 통신, Rust 라이브러리)은 aarch64용 빌드가 있어서 별도 컴파일 없이 설치됐다.
- 설치 결과: Miniforge conda 26.9.4, Python 3.12, torch 2.11.0+cpu, torchvision 0.26.0+cpu, LeRobot 0.6.2.
- ffmpeg/torchcodec은 설치하지 않았다. 카메라 녹화 단계에서 정한다.
- 접속 메시지의 `do-release-upgrade`(26.04)는 하지 않는다.

## ROS 2 Jazzy 와 실물 팔 드라이버

실물 팔 ros2_control 드라이버(`robot/src/so101_hardware`)를 RPi 에서 돌린다. 11/05 설치했다 (ros-base, desktop 아님).
설치는 sudo 비밀번호가 필요해 사람이 한다. 오래 걸리고 와이파이 SSH 가 자주 끊기므로 `tmux new -s apt` 안에서 실행한다
(끊기면 다시 접속해 `tmux attach -t apt`).

```bash
# 이 RPi 이미지는 noble-updates 저장소가 빠져 있었다. 없으면 ROS 설치 때 -dev 패키지 버전이 안 맞아 실패한다
sudo sed -i 's/^Suites: noble$/Suites: noble noble-updates/' /etc/apt/sources.list.d/ubuntu.sources
sudo apt update && sudo apt install -y software-properties-common curl
sudo add-apt-repository -y universe
export ROS_APT_SOURCE_VERSION=$(curl -s https://api.github.com/repos/ros-infrastructure/ros-apt-source/releases/latest | grep -F "tag_name" | awk -F\" '{print $4}')
curl -L -o /tmp/ros2-apt-source.deb "https://github.com/ros-infrastructure/ros-apt-source/releases/download/${ROS_APT_SOURCE_VERSION}/ros2-apt-source_${ROS_APT_SOURCE_VERSION}.$(. /etc/os-release && echo $VERSION_CODENAME)_all.deb"
sudo dpkg -i /tmp/ros2-apt-source.deb
sudo apt update
sudo apt install -y ros-jazzy-ros-base ros-dev-tools ros-jazzy-ros2-control ros-jazzy-ros2-controllers ros-jazzy-xacro ros-jazzy-robot-state-publisher ros-jazzy-moveit ros-jazzy-moveit-servo ros-jazzy-pick-ik ros-jazzy-rosbridge-suite
sudo rosdep init   # 처음 한 번
```

- **conda 와 섞지 않는다.** `conda init` 으로 로그인 때 base 가 켜지면 CMake 가 conda 의 Python(`~/miniforge3/bin/python3`)을 잡아
  `No module named 'catkin_pkg'` 로 빌드가 깨진다. `conda deactivate` 만으로는 안 빠질 때가 있어(tmux 등) PATH 에서 miniforge 를 뺀다.
  LeRobot 스크립트는 지금처럼 conda `lerobot` 에서.
- 워크스페이스: 노트북에서 커밋된 `robot/` 을 복사한다 (RPi 에 GitLab 로그인 정보를 두지 않는다). Git Bash, 레포 최상위에서:
  `git archive --format=tar HEAD robot | ssh a201@192.168.0.10 'mkdir -p ~/nuts && cd ~/nuts && rm -rf robot && tar -x'`
- rosdep 은 RPi 에 필요한 패키지만 대상으로 한다 (시뮬 패키지 robot_isaac, robot_gazebo 는 빼서 Isaac/Gazebo 의존성을 안 깐다).
  `mock_components` 는 정의가 없다고 나오지만 ros2_control 에 들어 있어 무시한다.

```bash
export PATH=$(echo "$PATH" | tr ":" "\n" | grep -v miniforge3 | paste -sd:)   # conda 빼기
source /opt/ros/jazzy/setup.bash
cd ~/nuts/robot
rosdep update
rosdep install --from-paths src/so101_hardware src/robot_moveit_config src/mm_connectivity src/mm_interfaces src/robot_description --ignore-src -r -y   # sudo
colcon build --symlink-install --packages-up-to robot_moveit_config so101_hardware --cmake-args -DPython3_EXECUTABLE=/usr/bin/python3
source install/setup.bash
```

- 11/05 RPi 빌드: 5개 패키지 37초.
- 손목 카메라(D405, `camera:=true`)를 쓰려면 `a201` 이 `video` 그룹에 있어야 한다.
  `sudo usermod -aG video a201` 뒤 다시 로그인하고 `groups` 에 video 가 보이는지 본다. 없으면 realsense 노드가
  `Cannot open '/dev/video2' Permission denied` 뒤 `No RealSense devices were found!` 로 카메라를 못 찾는다 (11/10 겪음).
- 머리 카메라(C920, `head_camera:=true`)는 -207 부터 `mm_drivers` `mjpeg_camera` 가 연다 (카메라 JPEG 를 풀지 않고 냄,
  `python3-opencv` 4.6.0 은 이미 있음, 11/17 확인). 전에 쓰던 usb_cam 은 11/13 설치: `sudo apt-get install -y ros-jazzy-usb-cam`
  (새 패키지 7개: usb_cam, camera-info-manager, camera-calibration-parsers, v4l-utils 와 v4l 라이브러리 3개. 기존 패키지 업그레이드 없음).
  `v4l2-ctl`(v4l-utils)은 런치가 자동 조절을 끌 때 계속 쓴다.
  지원 형식은 `v4l2-ctl -d /dev/head_camera --list-formats-ext` (MJPG 640x480 30fps 를 쓴다), 자동 초점/노출 상태는 `v4l2-ctl -d /dev/head_camera -l`.

**머리 카메라 실물 확인 (다음 실물 날)**

11/13 머리 카메라만 띄워 잰 값: `/head_camera/image_raw` 30.0 Hz, 압축 30.5 Hz, usb_cam CPU 한 코어의 약 18%.
usb_cam 0.8 의 자동 초점/노출 파라미터는 C920 에 안 먹어서(`unknown control 'exposure_auto'`), 런치가 3초 뒤
`v4l2-ctl` 로 끈다. 아래로 팔 런치와 함께 확인한 뒤 MR 을 올린다.

1. 194 브랜치를 배포하고 `teleop_real.launch.py hardware:=real_readonly camera:=true head_camera:=true mount:=vehicle` (tmux 안에서)
2. `v4l2-ctl -d /dev/head_camera -l | grep -E "auto|exposure|focus|white"`: `focus_automatic_continuous=0`, `auto_exposure=1`,
   `exposure_dynamic_framerate=0`, `white_balance_automatic=0` 인지
3. `ros2 topic hz` 로 `/wrist/color/image_raw/compressed`, `/head_camera/image_raw/compressed` 가 둘 다 30 근처인지, `top` 으로 CPU
   (기준: 손목만 30.16 fps, CPU 약 22%, 11/11)
4. 조종 화면(frontend Teleop)의 '머리 카메라' 칸에 영상이 나오는지. 초점(`focus_absolute`, 지금 0)은 카메라 위치를 고정한 뒤 화면을 보며 정한다
5. 시험 녹화 1개 -> `convert.py --act-v1 --cameras wrist head --include-failures` 로 변환해 `head_gap_max_ms`, `head_vs_main_max_ms` 확인

**웹 영상 압축 넘기기 확인 (ros_compressed, Pi CPU 줄이기)**

web_video_server 가 원본 영상을 다시 압축하지 않고 카메라 노드의 JPEG(`{토픽}/compressed`, 녹화와 같은 것)를 넘기는지 본다.
기준 (11/17, 팔 launch `camera:=true head_camera:=true touch:=true`, 조종 화면 열림): web_video_server 한 코어의 28~41 %,
usb_cam 23 %, realsense 41 % (깊이 포함).

1. 팔 launch 를 평소처럼 띄우고 `top -o %CPU` 로 `web_video_server`·머리 카메라 노드(`usb_cam_node_exe`, -207 뒤 `mjpeg_camera.py`)·`realsense2_came` 값을 적는다 (조종 화면은 mjpeg)
2. 브라우저에서 `http://<Pi>:8080/stream?topic=/head_camera/image_raw&type=ros_compressed` 와
   `...topic=/wrist/color/image_raw&type=ros_compressed` 를 연다. 둘 다 영상이 나오는지 (안 나오면 `ros2 topic hz /head_camera/image_raw/compressed`)
3. 조종 화면을 `VITE_ROBOT_VIDEO_TYPE=ros_compressed` 로 띄워 손목·머리 칸이 나오는지, 서버 중계는 `.env` `ROBOT_VIDEO_TYPE=ros_compressed`
4. 1 과 같은 화면 수로 `top` 을 다시 적는다. web_video_server 가 줄고, 카메라 노드는 압축을 맡아 조금 늘 수 있다 (녹화 중이면 원래 하던 압축이다)
5. 망 사용량: `ros2 topic bw /wrist/color/image_raw/compressed` (JPEG 품질 기본 95 라 mjpeg 품질 70 보다 프레임이 크다). 관제 화면이 서버를 거쳐 끊기면 적는다
6. 시험 녹화 1개를 변환해 전과 같은지 (녹화 토픽은 바꾸지 않았다)

**머리 카메라 JPEG 그대로 내기 확인 (mjpeg_camera, -207)**

usb_cam 대신 `mm_drivers` `mjpeg_camera` 가 C920 의 JPEG 를 풀지 않고 `/head_camera/image_raw/compressed` 로 낸다.
기준 (11/17): usb_cam 한 코어의 23 %. 단계는 `robot/src/mm_drivers/README.md` 'mjpeg_camera' 실물 시험 1~8
(`top` 전후, `ros2 topic hz`·`bw`, 구독자가 없으면 `image_raw` 를 풀지 않음, 웹 두 형식, `v4l2-ctl` 값, 녹화 변환, USB 뽑기).

**읽기 확인 (토크 안 켬).** 서보 전원을 켠 채, 팔을 한 자세로 두고 두 방법으로 읽어 같은지 본다 (같은 포트라 하나씩).

1. conda `lerobot`: `python watch_base_pose.py --calib arm_calibration.yaml` (158 브랜치) → 관절 1~4 의 ° 를 적는다. 끝낸다.
2. ROS 터미널 (위 블록의 conda 빼기, `source /opt/ros/jazzy/setup.bash`, `source install/setup.bash` 까지 한 터미널): `ros2 launch robot_moveit_config teleop_real.launch.py hardware:=real_readonly`
3. 다른 ROS 터미널: `python3 robot/rpi/arm/joint_states_deg.py --raw robot/config/arm_calibration.yaml`
4. 관절 1~4 가 0.5° 안에서 같으면 통과. 0 rad 자세와 몇 자세에서 반복한다. 5번은 손으로 한 바퀴 넘게 돌려 값이 360° 를 넘어 이어지는지 본다.

- 드라이버는 시작할 때 서보 5개 응답, 모델(STS3215), Homing_Offset(보정 파일 값: 4번 -1945, 나머지 85) 를 확인하고 다르면 시작을 거부한다.
- 5번은 11/06 부터 스텝 모드(Operating_Mode 3)다. 지금 드라이버는 5번을 속도 모드(1)로 기대해서 `hardware:=real` 은 시작을 거부한다.
  드라이버를 스텝 모드로 고치기 전까지 실물 조종을 하려면 `wrist_roll_mode_trial.py --mode 1` 로 되돌린다 (아래 '5번 스텝 모드').

**실물 조종(`hardware:=real`) 운영 규칙.** STS3215 는 통신이 끊겨도 스스로 멈추지 않는다. 회전 모드인 5번은 USB 가 빠지거나 RPi 가 멈추면
마지막으로 받은 속도로 계속 돈다 (드라이버는 끊김을 알아채도 명령을 보낼 길이 없다). 그래서:

- 5번 최대 속도(`so101_real.ros2_control.xacro` 의 `max_velocity`)는 낮게 둔다. 지금 1.0 rad/s.
- 조종하는 동안 한 사람이 모터 배터리를 바로 뺄 수 있게 대기한다 (위 '움직임' 스크립트와 같은 규칙).
- USB 선은 RPi 쪽(USB-A)을 고정해 두고, 조종 중에 건드리지 않는다.

## Nav2 (2026-11-16 설치)

실물 주행(`mm_bringup` 의 `nav.launch.py`)에 필요한 Nav2 노드만 깔았다 (사람, sudo). 전체 `navigation2` 는 RViz·Qt 까지 243개
(설치 약 614 MB)라 화면 없는 Pi 에는 빼고, 최소 묶음 41개 + 따라 올라간 Kerberos 보안 업데이트 5개 (내려받기 약 11 MB, 설치 약 74 MB).
`nav2_bringup` 도 깔지 않았다 (launch 는 `mm_bringup` 이 노드를 직접 띄운다).

```bash
sudo apt-get update && sudo apt-get install -y \
  ros-jazzy-nav2-controller ros-jazzy-nav2-planner ros-jazzy-nav2-behaviors \
  ros-jazzy-nav2-bt-navigator ros-jazzy-nav2-smoother ros-jazzy-nav2-velocity-smoother \
  ros-jazzy-nav2-lifecycle-manager ros-jazzy-nav2-amcl ros-jazzy-nav2-collision-monitor \
  ros-jazzy-nav2-waypoint-follower ros-jazzy-nav2-mppi-controller \
  ros-jazzy-nav2-regulated-pure-pursuit-controller ros-jazzy-nav2-navfn-planner \
  ros-jazzy-nav2-costmap-2d ros-jazzy-nav2-behavior-tree
```

설치 뒤 확인 (11/16): 위 15개와 `nav2_map_server`(-65 때 설치)가 모두 1.3.13, 디스크 53%.

## 자동 시작과 통합 확인

Pi 가 켜지면 사용자 서비스 `mm-robot`(`systemd/mm-robot.service`)이 `mm_bringup robot.launch.py` 를 띄운다:
팔(`teleop_real.launch.py hardware:=real camera:=true touch:=true head_camera:=true mount:=vehicle`, web_video_server :8080,
rosbridge :9090), 차체 base_bridge, 서버 MQTT 브릿지(mqtt_bridge). 사람이 ssh 로 띄우지 않아도 서버(MQTT·영상 중계)와
조종 화면이 붙는다. 조종은 관제 웹 → 서버(API 8.6, `/ws/teleop`) → MQTT `teleop` → mqtt_bridge → teleop_node 다
(원격 조작 규격 v0.8). 작업대 시험용 rosbridge 직접(`ws://<Pi>:9090`)도 그대로 있다.

- 부팅 때 상태: 차체 MCU `DISABLED` (`/base/enable` 전에는 바퀴가 돌지 않는다), 팔 토크 없음 (⚠️ 첫 조종 세션 시작 때 켠다).
- 켜는 순서: 팔·차체 배터리(XT30)를 먼저, Pi 는 나중을 권한다. Pi 가 먼저 켜지면 서보가 답하지 않아 팔이 설정되지 않고
  조종 세션 시작이 `ARM_POWER_FAILED` 로 거부된다. ⚠️ 배터리를 꽂으면 teleop_node 가 2~4 s 안에 팔을 다시 붙인다
  (11/17 임시 조치, `mm_teleop` README 질문 28). 붙지 않으면 `systemctl --user restart mm-robot`.
- ⚠️ 서보 어댑터 USB 가 허브에서 잠깐 끊기면(11/17 1시간에 14번) 팔이 오류로 빠진다. teleop_node 가 같은 길로 다시 붙이고
  열려 있던 조종 세션은 끝낸다 (팔은 마지막 자세에서 힘을 유지한다). 다시 세션을 시작하면 된다. 끊김 자체는 어댑터를 Pi 에 바로 꽂아 푼다.
- 한 부분이 죽어도 나머지는 남는다. 차체 MCU 가 꺼져 있으면 base_bridge 만 끝난다: 차체를 켜고 `systemctl --user restart mm-robot`.
- `mount:=vehicle` 이 기본이다. 팔을 작업대에 두었으면 서비스 파일의 launch 줄에 `mount:=bench` 를 붙인다.
- dev 브로커에 시뮬이 `mm-01` 로 붙어 있으면 둘이 서로 끊는다 (클라이언트 ID 가 같다). 그때는 `mqtt:=false`.

설치 (한 번, 사람. 1·2 는 sudo):

1. `sudo loginctl enable-linger a201`: 로그인하지 않아도 부팅 때 사용자 서비스가 뜬다
2. `sudo apt install python3-paho-mqtt` (mqtt_bridge, -63)
3. 비밀번호 파일: `mkdir -p ~/.config/mm && install -m 600 /dev/null ~/.config/mm/robot.env` 뒤 편집기로
   `MQTT_PASSWORD=<mm-01 비밀번호>` 한 줄을 넣는다 (저장소·채팅에 남기지 않는다)
4. `mkdir -p ~/.config/systemd/user && cp ~/mm/current/robot/rpi/systemd/mm-robot.service ~/.config/systemd/user/`
   `&& systemctl --user daemon-reload && systemctl --user enable mm-robot` (서비스 파일이 바뀐 커밋을 배포하면 다시)
5. 손으로 띄운 launch 를 모두 끈 뒤 `systemctl --user start mm-robot` (장치를 둘이 같이 열 수 없다)

쓰기: 상태 `systemctl --user status mm-robot`, 로그 `journalctl --user -u mm-robot -f`. `deploy.sh` 는 다시 띄우지 않으니
배포 뒤 팔을 내려 두고 `systemctl --user restart mm-robot` (팔 토크가 꺼진다). 손으로 시험할 때는 `stop` 하고 평소처럼 launch.

**통합 확인 (통합 브랜치 `feat/#207-pi-integration`, 사람 둘: 조작자와 모터 배터리를 뺄 사람)**

| 단계 | 할 일 | 볼 것 |
| --- | --- | --- |
| 1 | PC: 손으로 띄운 ROS 가 Pi 에 없을 때 `robot/rpi/deploy.sh mm-01 origin/feat/#207-pi-integration` | 빌드 성공, Pi `readlink ~/mm/current` 가 그 커밋 |
| 2 | 위 설치 1~4, `sudo reboot` | |
| 3 | 부팅 뒤 ssh: `systemctl --user status mm-robot`, `journalctl --user -u mm-robot -b \| grep -E "ERROR\|died"`, `ros2 node list` | active. 오류 없음. `/base_bridge`, `/teleop_node`, `/touch_target`, `/head_camera/mjpeg_camera`, `/wrist`(realsense), `/web_video_server`, `/rosbridge_websocket`, `/mqtt_bridge` 가 있고 robot_state_publisher 는 하나 |
| 4 | 팔을 손으로 살짝 밀어 본다, `ros2 topic hz /joint_states` | 힘이 없다 (부팅 때 토크 없음). 관절 값이 나온다 |
| 5 | 바퀴를 띄우고 `ros2 run mm_drivers base_teleop_key.py`: `e` → `w` 한 번 → 스페이스 → `r` | 두 바퀴가 앞으로 (-50 부호), `ros2 topic hz /odom/wheel` 약 100 |
| 6 | 조종 화면(rosbridge `ws://<Pi>:9090`) 연결 → 세션 시작 → 관절 조그 → 세션 끝 | 세션 시작 때 팔이 그 자세 그대로 힘을 받는다 (튀지 않음). 세션 끝에도 힘을 유지. 터치 이동은 `mm_teleop` README '터치 이동 실물 시험' (깊이 848×480, 먼 곳 `NOT_FLAT`) |
| 7 | 손목·머리 영상: 조종 화면, 그리고 위 '웹 영상 압축 넘기기 확인' 2, `mm_drivers` README 'mjpeg_camera' | 둘 다 나온다 (mjpeg, ros_compressed) |
| 8 | 관제 화면에서 로봇 목록, mock 지시 (`mm_connectivity` README 'mqtt_bridge' 8) | `mm-01` 연결됨. 점검 지시는 `COMPLETED`(풀림 의심 → 서버가 정비 지시), 정비 지시는 체결 stub 이 `NG` 라 `FAILED` → 작업 `HALTED` |
| 9 | 조종 화면을 연 채 `top` 1분 | 아래 기준과 비교해 적는다 |
| 10 | 팔을 내려 둔 뒤 `systemctl --user stop mm-robot` | 로그에 base_bridge `0 명령과 DISABLE 보냄`, 팔 힘 빠짐 |
| 11 | 전원을 껐다 켠다 (배터리 먼저, Pi 나중) | 3 이 그대로 |
| 12 | 팔 배터리를 뺀 채 Pi 를 켠 뒤 세션 시작 → 배터리를 꽂고 5 s 뒤 다시 세션 시작 | 처음엔 `ARM_POWER_FAILED`. 꽂은 뒤 teleop 로그 `다시 설정함` → `관절 값을 다시 받게 함`, 다시 시작은 켜진다 (서비스를 다시 띄우지 않는다) |
| 13 | 세션 중 서보 어댑터 USB 를 3 s 뽑았다 꽂기 (`mm_teleop` README '다시 붙이기' 2) | 팔이 힘을 유지한 채 세션이 끝나고 2~4 s 안에 다시 붙는다. 다시 시작하면 조그가 된다 |

CPU 기준 (11/17 손으로 띄운 팔 launch + 차체, 코어 하나 기준 %, load 4.5): realsense 41 (깊이 1280×720), touch_target 40,
web_video_server 28~41, base_bridge 18~33, usb_cam 23 (→ mjpeg_camera), ros2_control 20, teleop_node 17,
joint_target_relay 15, rosbridge 11~16.

## 서보 어댑터

| 항목 | 값 |
| --- | --- |
| 보드 | Waveshare Bus Servo Adapter (A) V1.1, USB 칩 CH343 (`1a86:55d3`) |
| 점퍼 | B (USB-SERVO). A는 UART용 |
| 포트 | `/dev/servo_bus` (위 '장치 이름 고정'). 그 아래 `/dev/ttyACM*` 번호는 꽂는 순서에 따라 바뀐다 |
| 연결 | 보드 USB-C ↔ USB 허브 (11/12). `hardware-architecture.md` 4-2 는 RPi 검은색(USB 2.0) 포트에 직접. 허브로도 11/12 조작에 문제가 없었다 |
| 전원 | 모터는 12V를 DC 잭으로 따로 넣는다. USB 전원으로는 보드 칩만 켜지고 모터는 응답하지 않는다 |

- 보드 PWR LED가 켜져도 RPi가 인식하지 못할 수 있다. `sudo dmesg -w` 를 켜 두고 다시 꽂아 `ttyACM` 줄이 나오는지 본다. 케이스 때문에 USB-C가 끝까지 안 들어가거나, 충전 전용 선이면 이렇게 된다.
- 모터 ID는 이전 팀이 설정해 두었다. 2026-10-29 `arm/scan_motor_ids.py` (읽기 전용)로 확인한 결과 1,000,000 baud(LeRobot 기본값)에서 ID 1~5가 응답했고 모두 STS3215(모델 번호 777)이다. 따라서 LeRobot 가이드의 ID 설정(`lerobot-setup-motors`, 모터를 하나씩 분리해서 설정)은 하지 않는다.
- 모터 구성(MVP): ID 1~5만 쓴다. 도구 교체 기능을 MVP에서 빼서 6번 모터는 달지 않았다 (`Docs/END_EFFECTOR_PLAN.md` 는 6번 모터 기준).
- ID와 관절 대응은 LeRobot SO-101 순서와 같다 (2026-10-29 `arm/read_motor_positions.py` 로 손으로 움직여 확인). ID 1이 맨 아래, ID 5가 맨 위다.

  | ID | 관절 (LeRobot 이름) | 움직임 | 10/29 손으로 움직인 원시 값 범위 |
  | --- | --- | --- | --- |
  | 1 | shoulder_pan | 팔 전체 좌우 회전 | 763 ~ 1066 |
  | 2 | shoulder_lift | 위팔 위아래 | 849 ~ 1094 |
  | 3 | elbow_flex | 팔꿈치 굽힘 | 2065 ~ 2610 |
  | 4 | wrist_flex | 손목 위아래 | 1058 ~ 1945 |
  | 5 | wrist_roll | 손목 회전 (주축용) | 2100 ~ 2105 (끝에 잡을 부품이 없어 거의 못 돌림) |

  - ID 5(wrist_roll)는 도구를 단 뒤에도 손으로 안 돌았는데, 나사를 너무 조인 탓이었다. 10/29 약간 풀어서 손으로 돌아간다. 10/30 다시 읽었을 때 9 ~ 4091로 한 바퀴를 다 돌았다 (위치 제한 없음).
  - **할 일: ID 5의 EEPROM 잠금(Lock)이 소프트웨어로 걸려 있어 풀어야 한다** (10/29 HW 담당 안내, 미착수). 잠겨 있으면 위치 제한, 기준점 오프셋, 동작 모드 같은 EEPROM 값이 저장되지 않는다. LeRobot 0.6.2는 `disable_torque()` 가 Feetech 모터의 잠금을 풀고 `enable_torque()` 가 다시 잠근다 (`motors_bus.py`). 모터에 쓰는 작업이라 사람이 실행한다.
  - 원시 값은 한 바퀴 4096 단위(1 단위 약 0.088°)다. 위 범위는 손으로 움직여 본 만큼이고 관절 가동 범위가 아니다. 가동 범위는 캘리브레이션 때 기록한다.
- 모터 전원은 18650 4개 홀더를 보드 초록 단자에 연결해 쓴다. 전압은 HW 담당이 문제없다고 확인했다 (2026-10-29). 보드 입력 범위는 9~12.6V다.
- 뽑고 꽂을 때는 RPi 쪽(USB-A)을 쓴다. 보드 쪽 USB-C는 케이스 안에 있어 접촉이 불안정해지기 쉽다.

## 모터에 저장된 설정 (2026-10-30 읽음)

`arm/read_motor_settings.py` (읽기 전용)로 읽었다. 이전 팀이 남긴 EEPROM 설정과 현재 RAM 상태다.

| 레지스터 | ID 1~5 값 | 뜻 |
| --- | --- | --- |
| Torque_Enable | 0 | 토크 꺼짐. 손으로 움직일 수 있다 |
| Operating_Mode | 0 | 위치 모드 (ID 5도 같음. 연속 회전 아님) |
| Lock | 1 | EEPROM 쓰기 잠금. 5개 모두 같다. 가동 범위 제한과는 관계없다 |
| Homing_Offset | 85 | 5개 모두 같아서 관절별 보정 값이 아니다. **11/09 4번만 -1945 로 바꿈** (아래 '4번 영점') |
| Min / Max_Position_Limit | 0 / 4095 | 위치 제한 없음 |
| P / I / D | 32 / 0 / 32 | 튜닝은 67/68에서 |
| Acceleration / Maximum_Acceleration | 0 / 50 | |
| Goal_Velocity | 0 | 위치 모드에서 0은 최대 속도로 보인다. 움직일 때는 반드시 낮게 쓴다 |
| Max_Torque_Limit / Protection_Current / Overload_Torque | 1000 / 310 / 80 | |
| Present_Voltage / Present_Temperature | 106 ~ 108 (10.6 ~ 10.8V) / 32 ~ 34°C | |

- **이전 팀의 보정은 모터에 남아 있지 않다.** LeRobot으로 보정했다면 Homing_Offset이 관절마다 다르고 위치 제한이 관절별 범위로 들어가 있어야 한다. 보정 파일(JSON)을 따로 받은 것도 없어서 처음부터 다시 했다.
- ID 5를 주축(연속 회전)으로 쓰려면 Lock을 풀고 Operating_Mode를 바꿔야 한다. 주축 작업(67/68)에서 한다.

## 팔 보정 (2026-10-30)

결정 (10/30 AI 파트):

- **보정 값은 RPi 설정 파일(git)에 둔다.** 모터 EEPROM(Homing_Offset, 위치 제한)은 바꾸지 않는다. `hardware-architecture.md` 원칙 5와 같다. 그래서 `lerobot-calibrate` 는 쓰지 않는다 (EEPROM에 쓰고, 모터 6개 기준이다).
  예외: 4번 Homing_Offset (11/09, 아래 '4번 영점'). 다시 조립하기 어려워 EEPROM 으로 영점을 옮겼다.
- 파일: `robot/config/arm_calibration.yaml`. 팀 문서 9장 설정 파일 표에 팔 보정 파일이 없어 새로 정했다. ROS 드라이버 패키지(`mm_bringup` 등)가 생기면 옮길 수 있다.
- 변환식: `rad = sign * wrap(raw - raw_zero) * 2π / 4096` (`wrap` 은 [-2048, 2048)로 접기).
- ACT 데이터는 ROS 토픽(`/joint_states`, 손목 카메라)을 녹화해 LeRobot 형식으로 바꾸고, 단위는 rad로 한다.

기준 자세: URDF(`so101_arm.xacro`)는 공식 `so101_new_calib` 기반이라 **관절 0 rad = 가동 범위 가운데**다 (관절 limit이 0을 중심으로 대칭). LeRobot 보정 그림(`so_follower.py` 의 `_HOMING_POSITION_DIAGRAM`)과 같은 자세로, 정면을 보고 위팔 수직, 아래팔 앞으로 수평, 손목 일직선이다. 사진: [NVIDIA SO-101 보정 가이드](https://docs.nvidia.com/learning/physical-ai/sim-to-real-so-101/latest/07-calibrating-so101.html) 의 `calibration_pose.jpg`, `wrist_center.jpg`.

절차 (`arm/calibrate_arm.py`, 읽기 전용):

1. 기준 자세로 팔을 잡고 Enter: 관절 5개 원시 값을 기록한다.
2. 관절 1~4를 하나씩 양 끝까지 천천히 움직이고 Enter: 최소/최대를 기록한다. 4095/0 경계를 넘어도 이어서 센다.
3. 관절 1~4의 `raw_zero` 는 범위 가운데 `(min + max) / 2` (LeRobot과 같은 방식). ID 5는 범위가 없어 기준 자세 값을 쓴다.

결과:

| ID | 관절 | raw_zero | 범위 (raw) | 범위 (rad) | URDF limit (rad) | 비고 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | shoulder_pan | 2026 | 663 ~ 3388 | ±2.09 | ±1.92 | |
| 2 | shoulder_lift | 2038 | 842 ~ 3233 | ±1.83 | ±1.75 | |
| 3 | elbow_flex | 1999 | 893 ~ 3105 | ±1.70 | ±1.69 | 수평계로 맞춘 수평 자세(2069)와 6.2° 차이 |
| 4 | wrist_flex | 2038 | 865 ~ 3210 (11/09 부터 950 ~ 3210) | ±1.80 (11/09 부터 -1.67 ~ 1.80) | ±1.66 | 일직선 자세 2041과 일치 |
| 5 | wrist_roll | 4004 | 없음 (한 바퀴) | | -2.74 ~ 2.84 | 공구의 튀어나온 부분이 정가운데인 방향 |

- 범위 가운데가 모두 2048 근처다. 조립 때 모터를 가운데에 두고 조립한 것으로 보인다.
- 실측 범위가 URDF limit보다 조금 넓다 (1번 ±120° 대 ±110°, 4번 ±103° 대 ±95°). URDF 쪽이 보수적이라 위험하지는 않다. 시뮬레이터/MoveIt 담당에게 공유한다.
- **4번은 1차 측정 때 위쪽 끝에서 선이 걸려** 범위가 23° 좁게(868 ~ 2944) 나왔다. 선 배치는 HW 담당에게 확인을 부탁한다. 데이터 수집 중에도 걸릴 수 있다.
- 3번의 6.2° 차이는 URDF elbow_flex의 주석(`5-degree calibration offset applied to joint limits`)과 비슷한 크기라 범위 가운데를 0으로 썼다. 해석이라 확실하지 않다.
- 손으로 기준 자세를 잡으면 3번은 잴 때마다 2033 ~ 2098로 흔들렸다. 양 끝으로 잰 가운데(1994, 1999)가 더 잘 재현된다.
- 전원을 껐다 켠 뒤 기준 자세에서 읽은 값: 2053 / 2021 / 2098 / 2042 / 4007. 1, 2, 4, 5번은 3° 이내이고 3번은 9° (자세를 잡는 차이). 전원을 꺼도 0점은 유지된다.
- `sign` 은 LeRobot 규칙(원시 값이 커지는 쪽이 +)대로 모두 +1로 두었다. 1번은 확인했다 (아래 동작 시험).

남은 것:

- 시뮬레이터에서 관절별로 + 방향과 0 rad 모양을 실제 팔과 비교한다 (2~5번 sign, 3번 0점).
- **명세 차이 (사람 확인 필요)**: URDF는 wrist_roll을 `revolute` (±160°)로, `hardware-architecture.md` 는 ID 5를 주축(연속 회전)으로 적었다.

## 첫 동작 시험 (2026-10-30)

`arm/arm_move_trial.py` 로 shoulder_pan(ID 1) 하나만 움직였다. 모터에 명령을 보내는 첫 시험이다.

- 버스에 ID 1만 넣는다. Goal_Velocity 150 step/s, Acceleration 10으로 낮추고, Goal_Position을 현재 위치로 맞춘 뒤 토크를 켠다. 끝나면(에러, Ctrl+C 포함) 토크를 끈다.
- 보정 범위에서 양 끝 10°를 뺀 범위 밖이면 움직이지 않는다. 한 번에 최대 30°.
- 결과: +30°(341 raw) 이동 후 복귀, 오차 0.3° 이내 (목표 2503 → 2501, 2162 → 2165).
- **위치를 읽기 전에 이동이 끝날 때까지 기다려야 한다.** 2초 고정일 때는 341 raw(150 step/s로 2.3초 이상)를 다 가기 전에 읽어 오차가 4.5°로 보였다. 대기 시간을 `거리 / 속도 + 1초` 로 바꿨다.
- **원시 값 + 방향은 위에서 봐서 시계 방향이다.** URDF shoulder_pan 관절 축은 `rpy="π 0 -π"` 로 아래를 향해 + rad도 시계 방향이므로 sign +1이 맞다.

## 4번 영점 (2026-11-09, -172 리뷰 1)

- 증상: 11/05 읽기 비교 때 4번이 -173 ~ -178° 로 보정 범위(±103°) 밖이었다. 11/09 손목을 일직선으로 맞추고 읽으니 raw 11~15 (보정 기준 2041, 약 -178°).
- Homing_Offset 은 85 그대로였다. 11/04 손목 카메라를 달 때 4번 서보 혼/링크가 180° 돌아간 채 조립된 것으로 본다 (추정).
- 그대로 두면 일직선 자세가 raw 0/4095 경계 옆이라, 위치 모드 서보가 경계를 넘는 짧은 이동 대신 반대쪽으로 거의 한 바퀴 돈다. yaml 의 raw_zero 만 바꾸는 방법은 그래서 쓰지 않았다.
- 조치: 다시 조립하기 어려워 `homing_offset_trial.py --id 4 --target 2041` 로 EEPROM Homing_Offset 을 85 -> -1945 로 바꿨다 (사람 실행).
  쓴 직후 일직선 2041 (목표와 0칸), 모터 전원 재시작 뒤에도 -1945, Lock 1 유지.
- 범위: 손으로 잰 위쪽 끝 3189 (보정 3210 과 2° 차이라 그대로). 아래쪽 끝은 **손목 카메라가 닿아 930** (꾹 누르면 924, 2번 재현). 보정 865 보다 6° 좁다.
  `raw_min` 을 950 (여유 20칸, 약 1.8°), `rad_min` -1.6690 으로 줄였다. raw_zero 2038 은 그대로라 ACT v1 데이터와 rad 기준이 같다.

## 5번 스텝 모드 (진행 중)

5번(wrist_roll)은 볼트 체결용 주축이다. 속도 모드(1)는 통신이 끊기면 마지막 속도로 계속 돌기 때문에, 서보가 돌 양을 직접 아는 스텝 모드(3)로 정했다 (11/06).

- 레지스터: Operating_Mode 3 이면 Goal_Position 이 '지금 위치에서 몇 칸 더 갈지' 가 된다. 부호 bit 15 (sign_magnitude) 라 한 명령은 최대 32767칸 (약 7.99바퀴).
  속도는 Goal_Velocity(step/s), 가속은 Acceleration 으로 정한다.
- 11/06 `wrist_roll_mode_trial.py --mode 3` 로 바꿨다 (사람 실행). 모터 전원 재시작 후에도 모드 3, Lock 1 유지.
- 스텝 모드에서는 켤 때 Present_Position 이 0 이다. 이동이 끝나면 다시 0 근처로 돌아가는 것으로 보인다 (추정). 회전량은 테이프 표시와 이동 중 값을 같이 본다.

시험 (`wrist_roll_step_trial.py`, 렌치 공중, 300 step/s, Acceleration 10, 사람 실행):

| 시험 | 명령 | 결과 | 상태 |
| --- | --- | --- | --- |
| A | `--turns 0.25` | 눈으로 90° 돎. 스크립트 누적은 +3칸 (위 '0 으로 돌아감' 때문) | 11/06 끝 |
| A | `--turns 1` | 살짝 움직이고 0.2초에 멈춤 | 원인 확인 필요 |
| A' | `--turns 0.9` | 끝까지 돌면 1바퀴 막힘 원인은 Max_Position_Limit 4095 (추정). 그러면 Min/Max 0/0 (다회전) 검토 | **다음 할 일** |
| A | `--turns 1`, `--turns 3` | 명령 대비 실제 오차 (테이프 + 스크립트 '이동 중 최대 누적') | |
| B | `--turns 1 --then-turns 0.5 --then-after 5` | 도는 중 새 명령이 더해지나(1.5바퀴) 바뀌나. 드라이버 설계를 정한다 | |
| C | `--turns 3` 중 USB 를 RPi 쪽에서 뽑음 | 남은 양만 돌고 멈추나, 추가 회전량. '미리 보내는 양' 상한의 근거 | |
| D | `--turns 7`, `--turns 7.9997` | 한 명령 최대 (8바퀴는 32768 이라 넘침) | |

- 실행: RPi tmux 안에서 `conda activate lerobot` 뒤 홈 폴더에서. 한 사람이 모터 배터리를 바로 뺄 수 있게 대기한다.
- 매 실행마다 `wrist_roll_step_<시각>.csv` (t_s, present_position, total_steps) 가 홈 폴더에 남는다.
- 시작 위치는 매번 테이프 가운데로 맞추지 않아도 된다 (상대 이동). 다만 눈으로 각도를 재려면 시작 때 테이프 위치를 적어 둔다.
- 기대와 다르게 움직이면 `wrist_roll_mode_trial.py --mode 0` 으로 위치 모드로 되돌리고 다시 정한다.

## 시계: 게이트웨이 NTP로 맞춘다

**현장 망은 외부 NTP(UDP 123)를 막는다.** 2026-10-28 `ntp.ubuntu.com`, `time.google.com`, `time.cloudflare.com`, `kr.pool.ntp.org` 모두 `Timed out waiting for reply ... :123`. 대신 **망의 게이트웨이 `192.168.0.1` 이 NTP 응답을 준다.** RPi5에 RTC 배터리가 없어서 전원이 꺼지면 시간을 잃으므로, 부팅 때마다 게이트웨이에서 받아 오게 설정했다.

시계가 틀리면 그 이후에 발급된 인증서를 '아직 유효하지 않음'으로 보고 HTTPS가 실패한다 (pip, git, conda). 녹화 데이터의 타임스탬프도 틀어진다.

설정 (2026-10-28 적용, `/etc/systemd/timesyncd.conf.d/ntp.conf`):

```ini
[Time]
NTP=192.168.0.1 time.google.com time.cloudflare.com kr.pool.ntp.org
```

- 게이트웨이를 맨 앞에 둔다. 공용 서버는 현장 망에서는 막혀 있지만 다른 망에서 쓰도록 남겨 둔다.
- 게이트웨이 주소는 `ip route | grep default` 의 `via` 뒤 값이다. 망이 바뀌어 주소가 달라지면 이 파일도 고친다.
- 적용: `sudo systemctl restart systemd-timesyncd`

확인 (RPi bash, 경로 상관없음):

```bash
timedatectl timesync-status | head -3     # Server: 192.168.0.1, Packet count 1 이상
journalctl -u systemd-timesyncd -b --no-pager | grep -E "Contacted|synchronization"
```

- 로그에 `Contacted time server 192.168.0.1:123` 줄이 있어야 성공이다.
- 와이파이 연결이 바뀌면 막힌 공용 서버부터 시도할 때가 있다. 서버마다 10초씩 기다리므로 게이트웨이로 돌아오기까지 1~2분 걸릴 수 있다 (10/28 13:07~13:09 실제로 겪음).
- 재부팅 후 수동 설정 없이 게이트웨이로 맞는 것을 확인했다 (10/28 13:14 재부팅, 13:15:28 `Initial clock synchronization`).

**비상용: 수동으로 맞추기** (NTP가 안 될 때)

```bash
curl -sI http://www.google.com | grep -i '^date:' | cut -d' ' -f2- | tr -d '\r'   # 값이 나오는지 먼저 확인
sudo date -s "$(curl -sI http://www.google.com | grep -i '^date:' | cut -d' ' -f2- | tr -d '\r')"
date
```

- **https가 아니라 http로 받는다.** 시계가 틀린 상태에서는 https 요청이 인증서 오류로 실패하고, curl 결과가 비면 `date -s ""` 가 되어 그날 00:00으로 설정된다 (10/28 실제로 겪음).
- 첫 줄에서 `Wed, 28 Oct 2026 04:03:07 GMT` 처럼 값이 나올 때만 둘째 줄을 실행한다.

## 전원

- **RPi 전원은 맨 마지막에 켠다.** 서보 어댑터 USB, 카메라, 모터 12V 전원까지 다른 연결을 모두 마친 뒤 RPi 전원(전원선 또는 배터리)을 꽂는다. 순서를 지키지 않으면 RPi가 고장 날 수 있다 (2026-10-29 팀 안내).
- RPi가 켜져 있는 동안 모터 12V 전원을 껐다 켜지 않는다. 모터 3핀 케이블은 12V가 켜진 채로 옮겨 꽂아도 된다 (2026-10-29 HW 담당 확인). 모터 ID 설정처럼 모터를 하나씩 바꿔 연결할 때 이 방법을 쓴다.
- 전원을 끌 때는 RPi를 먼저 종료(`sudo shutdown -h now`)하고 LED가 꺼진 뒤 RPi 전원, 12V 순서로 뺀다.
- **RPi5 본체의 전원 버튼을 짧게 누르면 바로 정상 종료된다.** 10/29 17:48 SSH가 갑자기 끊긴 원인이었다 (`journalctl -b -1` 에 `Power key pressed short`). 팔을 옮길 때 버튼이 눌리지 않게 한다.
- 접속 메시지에 `This power supply is not capable of supplying 5A` 가 나온다. 5V 5A(27W) 어댑터가 아니면 USB 주변기기 전력이 제한된다.
- 서보 어댑터는 12V를 따로 받지만, 손목 카메라 D405는 USB 전원을 쓰므로 인식이 안 되거나 끊기면 먼저 의심한다. 어댑터 사양은 HW 담당과 확인한다.

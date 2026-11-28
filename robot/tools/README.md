# robot/tools

시뮬레이터 PC(Ubuntu 24.04, ROS 2 Jazzy, Gazebo Harmonic)에서 쓰는 운영·시연·분석 스크립트.
원래 집 시뮬레이터 노트북 홈 디렉터리에 있던 것을 옮겨, 하드코딩 경로를 없애고 CPU 온도 읽는 방법을 고쳤다.

- 작업 공간은 기본 `~/ros2_ws`. 다르면 `ROS_WS=<경로>`로 실행한다.
- 원격 주소는 Tailscale IP를 자동으로 쓴다. 바꾸려면 `SIM_HOST=<주소>`.
- 공용 함수(`ros_env`, `cpu_temp`, `sim_host`)는 `common.sh`에 있다.

## 온도 관리 (먼저 읽기)

집 노트북은 쉽게 과열된다 (원본 메쉬 충돌 형상으로 98°C, Gazebo 화면을 켜면 85°C).

| 작업 | 터보 부스트 | 온도 감시 |
| --- | --- | --- |
| MoveIt (계획·IK·충돌 검사) | 끔 (`cpu_limit.sh noboost`) | `temp_watch.sh` |
| Gazebo | 끔 (`cpu_limit.sh noboost`, -77 측정: 공장 월드 + 전체 로봇 + LiDAR에서 실시간 0.999배, 최고 47°C) | `temp_watch.sh` (`foxglove.sh`는 자동으로 켬) |

- **CPU 온도는 `k10temp`(AMD) / `coretemp`(Intel)로 읽는다.** `thermal_zone`은 이 노트북에서 메인보드(acpitz) 하나뿐이라 CPU보다 20°C 넘게 낮다.
  10/28 이전 스크립트와 기록(예: "공장 월드 최고 55°C")은 메인보드 온도다.
- 부스트 설정은 재부팅하면 켜짐으로 돌아간다.

| 스크립트 | 내용 |
| --- | --- |
| `temp_watch.sh [로그]` | CPU 온도 1초 기록, 88°C(`TEMP_LIMIT`) 이상이면 Gazebo·MoveIt·ROS 프로세스 정지 |
| `cpu_limit.sh noboost \| <MHz> \| restore \| show` | 부스트 끄기 / 최대 클럭 제한 (sudo 필요) |
| `thermal_probe.sh` | 대기 60 s → 공장 월드 최대 300 s 동안 온도·클럭·팬·실시간 배율 기록 (`/tmp/thermal_probe.log`) |

## 시뮬레이터 실행·확인

노트북에서 Gazebo·RViz 화면은 켜지 않는다 (과열). 화면 없이 띄우고 회사 PC Lichtblick이나 브라우저로 본다.

| 스크립트 | 내용 |
| --- | --- |
| `foxglove.sh start [world] \| stop \| status` | 공장 월드 + 전체 로봇 + foxglove_bridge(:8765) + 온도 감시. Lichtblick은 **3D 패널**, Mesh up axis = Z-up |
| `jsp_check.sh start [robot\|arm] \| stop` | Gazebo 없이 관절 슬라이더(노트북 화면, RDP) + Lichtblick 3D |
| `stream.sh start [WxH] [Hz] \| stop \| status` | 카메라 화면을 브라우저로 송출 (`http://<시뮬 PC>:9090`, `stream_server.py` 사용) |
| `capture_demo.sh` | 화면 없이 시연 동작을 녹화해 `/tmp/factory_demo.mp4` |
| `demo_motion.sh` | 시연 동작: 주행 → 팔 뻗기 → 그리퍼 → 접기 (시뮬레이터가 떠 있어야 함) |
| `robot_test.sh` | 빌드 → URDF·월드 검사 → 주행·팔 명령 → 실시간 배율·최고 온도 |

## 분석

| 스크립트 | 내용 |
| --- | --- |
| `step.py <관절> <목표rad> [초]` | 관절 계단 응답 기록. 실기 응답과 비교해 Gazebo 관절 게인을 맞출 때 쓴다 |
| `jitter.py <초> <라벨>` | 관절별 떨림 진폭·주기 |
| `tf_dump.py` | 팔 링크 위치와 `/tf` 지연 (Lichtblick 화면과 비교용) |

## 충돌 메쉬 다시 만들기 (`mesh/`)

`robot_description/meshes/collision/so101/`의 충돌 메쉬를 만든 스크립트. visual 메쉬가 바뀔 때만 쓴다.

```bash
python3 mesh/hull_collision.py --out /tmp/hull          # 볼록 껍질 (면 200개 이하)
~/coacd_venv/bin/python mesh/jaw_decompose.py --out /tmp/hull   # 그리퍼 턱 볼록 조각 (coacd·trimesh 필요)
python3 mesh/geom_compare.py /tmp/hull                  # 원본 대비 오차 [mm]
```

`--out`을 빼면 저장소 메쉬를 덮어쓴다. 결과를 확인한 뒤에 덮어쓴다.

## 설치

`install_ros2_jazzy.sh`: 새 시뮬레이터 PC에 ROS 2 Jazzy, Gazebo Harmonic, MoveIt 2, ros2_control, foxglove_bridge, lm-sensors를 설치한다.
원격 접속 설정(SSH 키, RDP, Tailscale)은 PC마다 다르고 보안 설정이 들어 있어서 저장소에 넣지 않는다.

## 데이터셋 변환

`dataset/`: recorder 에피소드(MCAP) → LeRobot 데이터셋 변환기. ROS 없이 돌고 따로 가상환경을 쓴다. 사용법은 `dataset/README.md`.

## 조종 클라이언트

`teleop_web/index.html`: 브라우저 키보드로 공구 끝(TCP)을 움직이고 시연을 녹화한다. 파일을 브라우저로 열고 rosbridge에 연결한다. 로봇 쪽은 `ros2 launch robot_isaac moveit_isaac.launch.py teleop:=true rosbridge:=true`.

- 현장 망에서는 Tailscale 중계 대신 IAP 터널이 빠르다 (왕복 약 0.09 s): `gcloud compute start-iap-tunnel instance-20261029-130946 9090 --local-host-port=localhost:9091 --zone asia-northeast3-a` 후 `ws://localhost:9091`. GCP 방화벽 `allow-iap-rosbridge`(IAP 대역 → 9090)가 필요하다.

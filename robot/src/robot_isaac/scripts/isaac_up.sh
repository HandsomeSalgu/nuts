#!/usr/bin/env bash
# Isaac Sim 컨테이너를 준비하고 (재)생성한다. GCP L4 VM에서 실행.
#   URDF(메쉬 경로를 컨테이너 경로로 바꿈)·메쉬·월드 SDF·제어기 YAML·장면 스크립트를 $ISAAC_DATA 에 모으고,
#   재시작 정책(unless-stopped)으로 컨테이너를 띄운다 → VM을 다시 켜도 Isaac이 자동으로 뜬다.
# 로봇 모델이나 장면 스크립트를 바꾸면 빌드 후 이 스크립트를 다시 실행한다.
# UDP가 막힌 망에서 Tailscale로 화면을 볼 때: ISAAC_PUBLIC_IP=$(tailscale ip -4) isaac_up.sh
# 로봇을 설비 앞에 두고 시작할 때 (주행 없는 MVP, config/sim_mission.yaml 의 spawn 과 같은 값):
#   ISAAC_SPAWN=0.925,0,0 isaac_up.sh
# 시연 대기 (자동 시연이 정차 위치까지 0.5 m 전진, auto_demo.py 기본값): ISAAC_SPAWN=0.425,0,0 isaac_up.sh
# 조종 화면에 측면뷰(/sim/side_view/image_raw)를 띄울 때: ISAAC_SIDE_CAMERA=1 isaac_up.sh
set -euo pipefail

ROS_WS=${ROS_WS:-$HOME/ws}
DATA=${ISAAC_DATA:-$HOME/isaac_robot}
IMAGE=${ISAAC_IMAGE:-nvcr.io/nvidia/isaac-sim:6.2.0}
MOUNT=/tmp/robot # 컨테이너 안 경로 (isaac_moveit.py --root 기본값)
# 셰이더·DerivedData 캐시(약 600 MB). 컨테이너 안에만 두면 다시 만들 때마다 첫 렌더링까지 5~6분 걸린다
CACHE=${ISAAC_CACHE:-$HOME/isaac_cache}

set +u
source /opt/ros/jazzy/setup.bash
source "$ROS_WS/install/setup.bash"
set -u
desc=$(ros2 pkg prefix --share robot_description)
moveit=$(ros2 pkg prefix --share robot_moveit_config)
isaac=$(ros2 pkg prefix --share robot_isaac)

mkdir -p "$DATA"
xacro "$moveit/config/mobile_manipulator.urdf.xacro" |
    sed "s#package://robot_description/#$MOUNT/robot_description/#g" >"$DATA/mobile_manipulator.urdf"
rm -rf "$DATA/robot_description"
cp -rL "$desc" "$DATA/robot_description"
cp "$moveit/config/ros2_controllers.yaml" "$isaac/isaac/isaac_moveit.py" "$isaac/isaac/sdf_world.py" "$DATA/"
# usd/ 는 컨테이너가 만든 파일이라 권한을 못 바꿀 수 있다 (장면 스크립트가 시작할 때 지운다)
chmod -R a+rwX "$DATA" 2>/dev/null || true
mkdir -p "$CACHE/kit"
chmod a+rwX "$CACHE/kit"

if sudo docker rm -f isaac-sim >/dev/null 2>&1; then
    sleep 5 # 바로 띄우면 이전 프로세스가 GPU·포트를 놓기 전이라 한 번 죽고 재시작된 적이 있다
fi
sudo docker run -d --name isaac-sim --restart unless-stopped --gpus all \
    -e ACCEPT_EULA=Y -e PRIVACY_CONSENT=Y -e FASTDDS_BUILTIN_TRANSPORTS=UDPv4 \
    -e ISAAC_PUBLIC_IP="${ISAAC_PUBLIC_IP:-}" -e ISAAC_SPAWN="${ISAAC_SPAWN:-}" \
    -e ISAAC_SIDE_CAMERA="${ISAAC_SIDE_CAMERA:-}" -e ISAAC_RENDER_HZ="${ISAAC_RENDER_HZ:-}" \
    --network=host -v "$DATA:$MOUNT" -v "$CACHE/kit:/isaac-sim/kit/cache" --entrypoint bash "$IMAGE" \
    -c "./python.sh $MOUNT/isaac_moveit.py --headless"

echo "Isaac 시작됨 (준비까지 1~2분): sudo docker logs -f isaac-sim 2>&1 | grep SETUP"

#!/bin/sh
# 펌웨어 호스트 테스트 (firmware/): 하드웨어와 HAL 없이 PC gcc 로 순수 C 부분을 돌린다.
#   mcu_proto: 프레임·CRC·생성 메시지 (interfaces/mcu/messages.yaml 테스트 벡터)
#   base_fw:   차체 앱 (가짜 모터·엔코더로 상태 기계·명령 끊김·스톨·폭주·과전류·시험 duty)
#   equip_fw:  설비 앱 (가짜 이송축으로 원점·왕복·머묾·정지·주차·원점 오차·고장)
# STM32 빌드·실물 시험은 CubeIDE 에서 사람이 한다 (firmware/base_fw/README.md).
cd "$(git rev-parse --show-toplevel)/firmware" || exit 1

CC=${CC:-gcc}
if ! command -v "$CC" >/dev/null 2>&1; then
  # Jenkins 이미지(infra/jenkins/Dockerfile)에는 아직 gcc 가 없다
  echo "$CC 없음 - 펌웨어 호스트 테스트 건너뜀"
  exit 0
fi

out=$(mktemp -d) || exit 1
trap 'rm -rf "$out"' EXIT
CFLAGS="-std=c99 -Wall -Wextra -Werror -O2"
status=0

$CC $CFLAGS -o "$out/mcu_proto" common/mcu_proto/test/test_mcu_frame.c common/mcu_proto/mcu_frame.c \
  && "$out/mcu_proto" || status=1

$CC $CFLAGS -Ibase_fw/app -Icommon/mcu_proto -o "$out/base_fw" base_fw/test/test_base_app.c \
  base_fw/app/base_app.c base_fw/app/wheel_ctrl.c common/mcu_proto/mcu_frame.c -lm \
  && "$out/base_fw" || status=1

$CC $CFLAGS -Iequip_fw/app -Icommon/mcu_proto -o "$out/equip_fw" equip_fw/test/test_equip_app.c \
  equip_fw/app/equip_app.c common/mcu_proto/mcu_frame.c -lm \
  && "$out/equip_fw" || status=1

# 펌웨어는 동적 할당을 쓰지 않는다 (CLAUDE.md: NUCLEO RAM 20KB)
if grep -rnE '\b(malloc|calloc|realloc|free)\s*\(' --include='*.c' --include='*.h' . | grep -v '/test/'; then
  echo "펌웨어에 동적 할당이 있다"
  status=1
fi
exit $status

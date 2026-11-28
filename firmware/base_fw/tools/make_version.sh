#!/bin/sh
# 펌웨어에 git 커밋을 새긴다 (BASE_INFO·EQ_INFO). CubeIDE 프로젝트 속성 → C/C++ Build → Settings →
# Build Steps → Pre-build steps 에 넣는다:  sh ../../tools/make_version.sh ../Core/Inc/fw_version.h
# (경로는 프로젝트 위치에 맞춘다). git 이 없으면 0 과 dirty 로 쓴다.
out=${1:-fw_version.h}
hash=$(git rev-parse --short=8 HEAD 2>/dev/null || echo 00000000)
dirty=0
git diff --quiet HEAD -- 2>/dev/null || dirty=1
printf '/* make_version.sh 가 만든 파일 - 커밋하지 않는다 */\n#define FW_GIT_HASH 0x%su\n#define FW_GIT_DIRTY %su\n' "$hash" "$dirty" > "$out"

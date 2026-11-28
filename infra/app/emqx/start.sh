#!/bin/sh
# EMQX 시작 스크립트 (infra/app/compose.yml 의 emqx 서비스가 쓴다).
# 계정은 .env 가 기준이다. 그래서 시작할 때마다 내장 DB 를 비우고 .env 의 비밀번호로 계정을 다시 만든다.
# EMQX 는 시작 파일(bootstrap)로 넣은 계정을 덮어쓰지 않아서, DB 를 남겨 두면 바꾼 비밀번호가 반영되지 않는다.
# 대신 브로커가 다시 시작되면 세션·보관 메시지가 사라지고 로봇이 다시 접속한다.
#
# 환경 변수 (infra/app/.env.example):
#   MQTT_BACKEND_PASSWORD  백엔드 계정(backend) 비밀번호
#   MQTT_ROBOT_PASSWORDS   로봇 계정 목록. "mm-01:비밀번호,mm-02:비밀번호" (계정 이름 = 로봇 ID)
#   MQTT_EQUIPMENT_PASSWORDS  설비 게이트웨이 계정 목록. "eq-lin-01:비밀번호" (계정 이름 = 설비 ID,
#                          Docs/spec/equipment-protocol.md 7장)
set -eu

data=/opt/emqx/data
conf=/opt/emqx/etc/a201

: "${MQTT_BACKEND_PASSWORD:?MQTT_BACKEND_PASSWORD 필요}"

rm -rf "$data/mnesia"
mkdir -p "$data/configs"
cp "$conf/cluster.hocon" "$data/configs/cluster.hocon"

users="$data/a201-users.csv"

# "아이디:비밀번호,아이디:비밀번호" 목록을 CSV 줄로 낸다.
# 아이디 형식을 막아 두어야 다른 계정(backend, 로봇, 설비)의 토픽 권한(acl.conf)을 흉내 낼 수 없다.
#   $1 변수 이름(오류 메시지용)  $2 목록  $3 아이디 정규식  $4 예시 아이디
add_accounts() {
  for entry in $(echo "$2" | tr ',' ' '); do
    id="${entry%%:*}"
    password="${entry#*:}"
    # 비밀번호는 로그에 남기지 않는다
    if ! echo "$id" | grep -Eq "$3"; then
      echo "$1: 아이디 형식이 아님 ($4 형식): $id" >&2
      exit 1
    fi
    if [ -z "$password" ] || [ "$password" = "$entry" ]; then
      echo "$1: $id 의 비밀번호가 없음 ($4:비밀번호 형식)" >&2
      exit 1
    fi
    echo "$id,$password,false"
  done
}
umask 077
{
  echo "user_id,password,is_superuser"
  echo "backend,$MQTT_BACKEND_PASSWORD,false"
  add_accounts MQTT_ROBOT_PASSWORDS "${MQTT_ROBOT_PASSWORDS:-}" '^mm-[0-9]+$' mm-01
  add_accounts MQTT_EQUIPMENT_PASSWORDS "${MQTT_EQUIPMENT_PASSWORDS:-}" '^eq-[a-z0-9_-]{1,47}$' eq-lin-01
} >"$users"

exec /usr/bin/docker-entrypoint.sh /opt/emqx/bin/emqx foreground

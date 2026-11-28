#!/usr/bin/env bash
# 시뮬 시험용 MQTT 브로커(EMQX, 통신 규격 7장 D-2)를 도커로 띄운다. GCP VM 등에서 실행.
#   broker_up.sh            127.0.0.1:1883 만 연다 (같은 VM 의 sim_mission·mock_server)
#   MQTT_BIND=0.0.0.0 broker_up.sh   다른 PC(Tailscale)의 mock_server 도 붙게 할 때
# ⚠️ 인증 없음(익명 허용). 시험용이다. 공인 IP 로 1883 을 열지 않는다 (GCP 방화벽은 그대로 둔다).
# 대시보드는 127.0.0.1:18083 (SSH 터널로 본다).
set -euo pipefail

IMAGE=${EMQX_IMAGE:-emqx/emqx:5.8.6}
BIND=${MQTT_BIND:-127.0.0.1}

sudo docker rm -f a201-emqx >/dev/null 2>&1 || true
sudo docker run -d --name a201-emqx --restart unless-stopped \
    -p "$BIND:1883:1883" -p 127.0.0.1:18083:18083 "$IMAGE"

for _ in $(seq 30); do
    if sudo docker exec a201-emqx emqx ctl status 2>/dev/null | grep -q "is started"; then
        echo "EMQX 준비됨: mqtt://$BIND:1883"
        exit 0
    fi
    sleep 1
done
echo "EMQX 가 30 s 안에 뜨지 않음: sudo docker logs a201-emqx" >&2
exit 1

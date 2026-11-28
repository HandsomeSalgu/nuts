"""서버(백엔드) 흉내: 설비에 명령을 보내고 결과를 기다린다 (equipment-protocol.md 8장 재가동 예시).

  uv run python -m gateway.devtools.server_cmds --broker mqtt://localhost:1883 restart
  uv run python -m gateway.devtools.server_cmds stop          # PARK → DISABLE (설비 정지)
  uv run python -m gateway.devtools.server_cmds cmds ENABLE HOME RUN:2.0 STOP

- 명령을 하나씩 보내고 그 `cmdId` 의 결과 이벤트(CMD_DONE·CMD_REJECTED·CMD_FAILED)를 기다린다.
- `cmd` 에 MQTT 5 메시지 만료 3초를 건다 (4.4).
- `--dup` 이면 마지막 명령을 같은 `cmdId` 로 한 번 더 보내 같은 `eventId` 가 오는지 본다 (6장).
- 받은 `connection`·`state`·`event` 를 출력하고, 모두 CMD_DONE 이면 종료 코드 0.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import sys
import time
from urllib.parse import urlparse

import paho.mqtt.client as mqtt
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties

from .. import protocol as P

FLOWS = {
    "restart": ["ENABLE", "HOME", "RUN:2.0"],
    "stop": ["PARK", "DISABLE"],
}
CMD_EXPIRY_S = 3


def connect(url: str, client_id: str, username: str | None, password: str | None):
    u = urlparse(url)
    ws = u.scheme in ("ws", "wss")
    c = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id,
        protocol=mqtt.MQTTv5,
        transport="websockets" if ws else "tcp",
    )
    if ws:
        c.ws_set_options(path=u.path or "/mqtt")
    if u.scheme in ("wss", "mqtts"):
        c.tls_set()
    if username:
        c.username_pw_set(username, password)
    port = u.port or {"mqtt": 1883, "tcp": 1883, "ws": 80, "wss": 443, "mqtts": 8883}[u.scheme]
    return c, u.hostname, port


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="서버 흉내: 설비 명령 보내기")
    ap.add_argument("--broker", default="mqtt://127.0.0.1:1883")
    ap.add_argument("--equipment-id", default="eq-lin-01")
    ap.add_argument("--client-id", default="mock-backend-equipment")
    ap.add_argument("--username", help="브로커 계정 (비밀번호는 환경 변수 MQTT_PASSWORD)")
    # 게이트웨이는 같은 cmdId 를 다시 실행하지 않고 이전 결과만 보낸다 (6장).
    # 실행할 때마다 다른 cmdId 가 되도록 기본값은 현재 시각(초)
    ap.add_argument("--task-id", type=int, default=None, help="cmdId 의 task (기본: 현재 시각)")
    ap.add_argument("--wait", type=float, default=40.0, help="명령마다 결과를 기다리는 시간 (s)")
    ap.add_argument("--dup", action="store_true")
    ap.add_argument("flow", choices=(*FLOWS, "cmds"))
    ap.add_argument("actions", nargs="*", help="flow=cmds 일 때. RUN 은 RUN:2.0")
    args = ap.parse_args(argv)

    eid = args.equipment_id
    if args.task_id is None:
        args.task_id = int(time.time())
    actions = FLOWS.get(args.flow) or args.actions
    if not actions:
        ap.error("보낼 명령이 없음")

    inbox: queue.Queue = queue.Queue()
    c, host, port = connect(
        args.broker, args.client_id, args.username, os.environ.get("MQTT_PASSWORD")
    )

    def on_connect(client, userdata, flags, reason, properties=None):
        for s in ("connection", "state", "event"):
            client.subscribe(P.topic(eid, s), qos=1)

    def on_message(client, userdata, msg):
        inbox.put((msg.topic.rsplit("/", 1)[-1], json.loads(msg.payload), msg.retain))

    c.on_connect, c.on_message = on_connect, on_message
    c.connect(host, port, keepalive=5)
    c.loop_start()

    def show(kind, m, retain=False):
        if kind == "state":
            print(
                f"  state  {m['mode']:<9} homed={m['homed']} rps={m['shaftRps']} "
                f"dir={m['direction']} parked={m['parked']} last={m['lastCmdId']}"
            )
        elif kind == "connection":
            print(f"  connection {m['connectionState']}{' (retain)' if retain else ''}")
        else:
            extra = {k: m[k] for k in ("cmdId", "reason", "detail", "mode") if k in m}
            print(f"  event  {m['type']} {extra}")

    def wait_result(cmd_id: str, limit: float):
        end = time.time() + limit
        while time.time() < end:
            try:
                kind, m, retain = inbox.get(timeout=0.5)
            except queue.Empty:
                continue
            show(kind, m, retain)
            if kind == "event" and m.get("cmdId") == cmd_id and m["type"].startswith("CMD_"):
                return m
        return None

    time.sleep(1.0)  # retain 된 connection·state 받기
    while not inbox.empty():
        show(*inbox.get())

    ok = True
    last = None
    for i, a in enumerate(actions, start=1):
        action, _, rps = a.partition(":")
        cmd = {
            "schemaVersion": P.SCHEMA_VERSION,
            "ts": P.now_ms(),
            "equipmentId": eid,
            "cmdId": f"eqc-{args.task_id}-{i}",
            "workOrderId": f"wo-{args.task_id}",
            "action": action,
        }
        if rps:
            cmd["shaftRps"] = float(rps)
        print(f"→ cmd {cmd['cmdId']} {action} {rps}")
        _publish_cmd(c, eid, cmd)
        res = wait_result(cmd["cmdId"], args.wait)
        if res is None:
            print(f"  ✗ {args.wait:.0f} s 안에 결과 없음")
            ok = False
            break
        last = (cmd, res)
        if res["type"] != "CMD_DONE":
            ok = False
            break

    if args.dup and last is not None:
        cmd, res = last
        print(f"→ 같은 cmdId 다시 {cmd['cmdId']}")
        _publish_cmd(c, eid, cmd)
        again = wait_result(cmd["cmdId"], 5)
        same = again is not None and again["eventId"] == res["eventId"]
        print(f"  {'✓' if same else '✗'} 같은 eventId 로 다시 옴: {same}")
        ok = ok and same

    c.loop_stop()
    c.disconnect()
    print("통과" if ok else "실패")
    return 0 if ok else 1


def _publish_cmd(c, eid: str, cmd: dict) -> None:
    props = Properties(PacketTypes.PUBLISH)
    props.MessageExpiryInterval = CMD_EXPIRY_S
    c.publish(P.topic(eid, "cmd"), P.dumps(cmd), qos=1, properties=props).wait_for_publish(5)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""로봇 단독 시험용 가짜 서버 (software-architecture.md 8장 tools/mock_server).

MQTT 로 지시(order)를 보내고 로봇의 state·event 를 받아 통신 규격대로 검사한다.
기준: Docs/spec/robot-server-protocol.md (v0.4). 백엔드 MQTT 연동이 붙기 전,
시뮬 로봇(sim-01, robot_isaac/sim_mission.py)과 명령 → 결과 반환을 확인하는 데 쓴다.

  # 정비 지시 1건 (기본: eq-lin-01-b01, HEX3)
  python3 run.py --broker localhost maintenance
  # 서버 흐름 흉내: 점검 → 판정(task-state.md 4장) → 비트마다 정비 → 복귀
  python3 run.py --broker localhost flow
  python3 run.py --broker localhost inspection --bolts eq-lin-01-b01 eq-lin-01-b02
  # 원격 조작 (Docs/spec/teleop-protocol.md v0.7): 시작 → JOINT 명령(기본 모두 0) → 터치 위치 → 끝
  python3 run.py --broker localhost --robot-id mm-01 teleop
  python3 run.py --broker localhost --robot-id mm-01 teleop --move   # ⚠️ 팔이 1초 움직인다

검사가 모두 통과하고 지시가 COMPLETED 면 종료 코드 0, 아니면 1. teleop 은 규격 검사가 통과하면 0.
"""

import argparse
import json
import queue
import sys
import time

import paho.mqtt.client as mqtt
from checks import (
    DEFAULT_BOLTS,
    OrderWatch,
    build_order,
    check_aim,
    check_joints,
    check_locate,
    check_teleop_event,
    check_teleop_state,
    judge,
    locate_request,
    teleop_actions,
    teleop_command,
)
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties

ORDER_EXPIRY = 3  # [s] 규격 6.1 메시지 만료


def now_ms() -> int:
    return int(time.time() * 1000)


class MockServer:
    def __init__(self, args):
        self.args = args
        self.robot = args.robot_id
        self.inbox = queue.Queue()  # (토픽 끝, 메시지, 받은 시각)
        self.robot_online = None
        kw = {"client_id": args.client_id, "protocol": mqtt.MQTTv5}
        if hasattr(mqtt, "CallbackAPIVersion"):  # paho 2.x / 1.6 둘 다
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, **kw)
        else:
            self.client = mqtt.Client(**kw)
        self.client.will_set(
            "mm/v1/server/connection", self._server_conn("CONNECTIONBROKEN"), qos=1, retain=True
        )
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

    def _server_conn(self, state: str) -> str:
        # 서버 메시지라 robotId 가 없다 (규격 4.6)
        return json.dumps({"schemaVersion": "1.0", "ts": now_ms(), "connectionState": state})

    def _on_connect(self, client, userdata, flags, reason, properties=None):
        for suffix in ("connection", "state", "event"):
            client.subscribe(f"mm/v1/{self.robot}/{suffix}", qos=1)
        # 원격 조작 답·공구 축·관절 값 (teleop 모드에서 본다. 토픽 끝 locate·aim·joints)
        client.subscribe(f"mm/v1/{self.robot}/telemetry/#", qos=0)
        client.publish("mm/v1/server/connection", self._server_conn("ONLINE"), qos=1, retain=True)

    def _on_message(self, client, userdata, msg):
        try:
            data = json.loads(msg.payload)
        except ValueError:
            print(f"!! {msg.topic}: JSON 아님", flush=True)
            return
        self.inbox.put((msg.topic.rsplit("/", 1)[-1], data, time.monotonic()))

    def start(self):
        self.client.connect(self.args.broker, self.args.port, keepalive=30)
        self.client.loop_start()
        # 로봇 connection 은 retain 이라 붙자마자 온다
        deadline = time.monotonic() + self.args.wait_robot
        while time.monotonic() < deadline and self.robot_online is None:
            self._drain(None, 0.2)
        if self.robot_online != "ONLINE":
            raise SystemExit(f"로봇 {self.robot} 연결 상태: {self.robot_online} (ONLINE 아님)")
        print(f"로봇 {self.robot} ONLINE", flush=True)

    def stop(self):
        self.client.publish(
            "mm/v1/server/connection", self._server_conn("OFFLINE"), qos=1, retain=True
        ).wait_for_publish(2.0)
        self.client.loop_stop()
        self.client.disconnect()

    def _drain(self, watch: OrderWatch | None, timeout: float):
        try:
            suffix, msg, at = self.inbox.get(timeout=timeout)
        except queue.Empty:
            return
        if suffix == "connection":
            self.robot_online = msg.get("connectionState")
            print(f"   connection {self.robot_online}", flush=True)
        elif suffix == "state" and watch:
            before = (watch.accepted_at, watch.rejected)
            watch.on_state(msg, at)
            if (watch.accepted_at, watch.rejected) != before:
                print(
                    f"   state {msg.get('orderId')} {msg.get('orderState')} "
                    f"rejected={msg.get('rejectedOrder')}",
                    flush=True,
                )
        elif suffix == "event" and watch:
            if msg.get("orderId") == watch.order_id:
                print(f"   {self._describe(msg, watch.sent_at, at)}", flush=True)
            watch.on_event(msg, at)

    @staticmethod
    def _describe(e: dict, t0: float, at: float) -> str:
        t = f"+{at - t0:6.1f}s"
        kind = e.get("type")
        if kind in ("STEP_STARTED", "STEP_FINISHED"):
            extra = e.get("result", "")
            if e.get("failureCode"):
                extra += f" {e['failureCode']}"
            if e.get("detail"):
                extra += f" ({e['detail']})"
            return f"{t} {kind:14} #{e.get('stepSeq')} {e.get('action')} {extra}"
        if kind == "INSPECTION_RESULT":
            return f"{t} {kind:14} {e.get('boltId')} {e.get('torqueMark')} {e.get('robotVerdict')}"
        if kind == "BIT_CHANGE_RESULT":
            return f"{t} {kind:14} {e.get('bitId')} {e.get('result')}"
        if kind == "FASTEN_RESULT":
            return f"{t} {kind:14} {e.get('boltId')} {e.get('result')} {e.get('durationMs')} ms"
        if kind == "ORDER_FINISHED":
            return (
                f"{t} {kind:14} {e.get('result')} failed={e.get('failedStepSeq')} "
                f"{e.get('failureCode')} eventCount={e.get('eventCount')}"
            )
        return f"{t} {kind} {json.dumps(e, ensure_ascii=False)}"

    def publish_expiring(self, suffix: str, payload: dict) -> None:
        """QoS 1, 만료 3 s (규격 6.1: order·instantActions)"""
        props = Properties(PacketTypes.PUBLISH)
        props.MessageExpiryInterval = ORDER_EXPIRY
        self.client.publish(
            f"mm/v1/{self.robot}/{suffix}", json.dumps(payload), qos=1, properties=props
        )

    def send(self, order: dict) -> OrderWatch:
        props = Properties(PacketTypes.PUBLISH)
        props.MessageExpiryInterval = ORDER_EXPIRY
        steps = " → ".join(s["action"] for s in order["steps"])
        print(f">> order {order['orderId']} {order['orderType']}: {steps}", flush=True)
        watch = OrderWatch(order, self.robot, time.monotonic())
        self.client.publish(f"mm/v1/{self.robot}/order", json.dumps(order), qos=1, properties=props)
        deadline = watch.sent_at + self.args.order_timeout
        while time.monotonic() < deadline:
            self._drain(watch, 0.2)
            now = time.monotonic()
            if watch.rejected or watch.complete(now):
                break
            if watch.accept_timed_out(now):
                print("!! 5 s 안에 수락·거절 없음 (서버라면 HALTED NO_RESPONSE)", flush=True)
                break
        return watch

    def report(self, watch: OrderWatch) -> bool:
        problems = watch.verify()
        result = (watch.finished or {}).get("result")
        if watch.accepted_at is not None:
            print(f"   수락까지 {watch.accepted_at - watch.sent_at:.2f} s", flush=True)
        if watch.duplicates:
            print(f"   중복 이벤트 {watch.duplicates}건 (eventId 로 거름)", flush=True)
        for p in problems:
            print(f"!! {p}", flush=True)
        ok = not problems and result == "COMPLETED"
        print(
            f"== {watch.order_id}: {result} / 규격 검사 {'통과' if not problems else '실패'}",
            flush=True,
        )
        return ok


class TeleopTrial:
    """원격 조작 한 번 (원격 조작 규격 v0.7).

    시작 → JOINT 명령 → 터치 위치 → 끝. 메시지 모양을 검사한다.
    """

    def __init__(self, server: MockServer, args):
        self.server, self.args = server, args
        self.robot = args.robot_id
        self.sid = f"tp-mock-{args.task_id}"
        self.states, self.events = [], []
        self.telemetry = {"locate": [], "aim": [], "joints": []}
        self.problems = []

    def pump(self, seconds: float, until=None) -> bool:
        """받은 메시지를 모은다. until() 이 참이 되면 일찍 끝낸다."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if until and until():
                return True
            try:
                suffix, msg, _ = self.server.inbox.get(timeout=0.05)
            except queue.Empty:
                continue
            if suffix == "state":
                self.states.append(msg)
            elif suffix == "event":
                self.events.append(msg)
            elif suffix in self.telemetry:
                self.telemetry[suffix].append(msg)
        return bool(until and until())

    def status(self, action_id: str) -> tuple:
        for state in reversed(self.states):
            for a in state.get("actionStates") or []:
                if a.get("actionId") == action_id:
                    return a.get("status"), a.get("reason")
        return None, None

    def act(self, kind: str, action_id: str, wait: float) -> tuple:
        msg = teleop_actions(self.robot, action_id, kind, self.sid, now_ms())
        self.server.publish_expiring("instantActions", msg)
        print(f">> {kind} {self.sid} ({action_id})", flush=True)
        self.pump(wait, lambda: self.status(action_id)[0] in ("FINISHED", "FAILED"))
        status, reason = self.status(action_id)
        print(f"   {kind}: {status} {reason or ''}", flush=True)
        return status, reason

    def event(self, etype: str, wait: float = 2.0) -> dict | None:
        def found():
            return [e for e in self.events if e.get("type") == etype]

        self.pump(wait, lambda: bool(found()))
        if not found():
            self.problems.append(f"{etype} 이벤트 없음")
            return None
        e = found()[-1]
        self.problems += check_teleop_event(e, etype, self.sid, self.robot)
        print(f"   event {etype} {e.get('reason') or ''}", flush=True)
        return e

    def commands(self) -> None:
        # ⚠️ --move 면 shoulder_pan 을 비율 0.2 로 1초쯤 움직인다. 기본은 모두 0 (자세 유지)
        joint = {"shoulder_pan": 0.2} if self.args.move else {}
        n = self.args.commands
        for seq in range(1, n + 1):
            msg = teleop_command(self.robot, self.sid, seq, now_ms(), joint if seq < n else {})
            self.server.client.publish(f"mm/v1/{self.robot}/teleop", json.dumps(msg), qos=0)
            self.pump(0.05)
        what = "shoulder_pan 0.2" if self.args.move else "모두 0"
        print(f">> teleop JOINT {n}개 50 ms 간격 ({what}, 마지막은 0)", flush=True)
        self.pump(1.2)  # teleop_node 상태는 1 Hz
        teleop = (self.states[-1].get("teleop") if self.states else None) or {}
        print(
            f"   state.teleop lastSeq {teleop.get('lastSeq')} holding {teleop.get('holding')} "
            f"armed {teleop.get('armed')} limited {teleop.get('limited')}",
            flush=True,
        )
        if not teleop.get("lastSeq"):
            self.problems.append("state.teleop.lastSeq 가 0 (명령이 teleop_node 에 닿지 않음)")

    def locate(self) -> None:
        request_id = f"loc-mock-{self.args.task_id}"
        msg = locate_request(self.robot, request_id, 320.0, 240.0, now_ms())
        self.server.client.publish(f"mm/v1/{self.robot}/teleop/locate", json.dumps(msg), qos=0)
        print(f">> teleop/locate {request_id} (320, 240)", flush=True)

        def answers():
            return [a for a in self.telemetry["locate"] if a.get("requestId") == request_id]

        if not self.pump(2.0, lambda: bool(answers())):
            self.problems.append("telemetry/teleop/locate 가 2 s 안에 오지 않음")
            return
        a = answers()[-1]
        print(
            f"   locate ok {a.get('ok')} {a.get('reason')} point {a.get('point')} "
            f"reachable {a.get('reachable')} {a.get('unreachable')}",
            flush=True,
        )
        self.problems += check_locate(a, request_id, self.robot)

    def run(self) -> bool:
        status, reason = self.act("teleopStart", f"ia-mock-{self.args.task_id}-1", 10.0)
        if status != "FINISHED":
            print(f"!! teleopStart {status} {reason} (규격 4.1)", flush=True)
            return False
        self.event("TELEOP_STARTED")
        self.pump(0.3)
        self.problems += check_teleop_state(self.states[-1], self.sid)
        self.commands()
        self.locate()
        aims, joints = self.telemetry["aim"], self.telemetry["joints"]
        print(f"   telemetry aim {len(aims)}개, joints {len(joints)}개", flush=True)
        for a in aims[:1]:
            self.problems += check_aim(a, self.robot)
        for j in joints[:1]:
            self.problems += check_joints(j, self.robot)
        if not joints:
            print("   주의: telemetry/joints 가 오지 않음 (/joint_states 가 없으면 보내지 않는다)")
        status, reason = self.act("teleopEnd", f"ia-mock-{self.args.task_id}-2", 7.0)
        if status != "FINISHED":
            self.problems.append(f"teleopEnd {status} {reason}")
        self.event("TELEOP_ENDED")
        self.pump(0.3)
        if self.states and self.states[-1].get("mode") != "IDLE":
            self.problems.append(f"끝난 뒤 state.mode {self.states[-1].get('mode')}")
        for p in self.problems:
            print(f"!! {p}", flush=True)
        verdict = "통과" if not self.problems else "실패"
        print(f"== 원격 조작 {self.sid}: 규격 검사 {verdict}", flush=True)
        return not self.problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("mode", choices=["inspection", "maintenance", "return", "flow", "teleop"])
    ap.add_argument("--move", action="store_true", help="teleop: ⚠️ shoulder_pan 을 1초 움직인다")
    ap.add_argument("--commands", type=int, default=20, help="teleop: 보낼 JOINT 명령 수 (50 ms)")
    ap.add_argument("--broker", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--robot-id", default="sim-01")
    ap.add_argument("--client-id", default="mock-server", help="backend-{환경} 과 겹치지 않게")
    ap.add_argument("--task-id", type=int, default=int(time.time()) % 100000)
    ap.add_argument("--equipment", default="eq-lin-01")
    ap.add_argument(
        "--bolts", nargs="+", help="기본: 체결 볼트 표에서 그 설비의 볼트 (정비는 첫 볼트)"
    )
    ap.add_argument("--bit", help="정비 비트. 기본: 체결 볼트 표에서 찾음")
    ap.add_argument("--order-timeout", type=float, default=900.0, help="지시 하나 [s]")
    ap.add_argument("--wait-robot", type=float, default=10.0, help="로봇 ONLINE 대기 [s]")
    args = ap.parse_args()

    table = [row for row in DEFAULT_BOLTS if row[0] == args.equipment]
    bit_of = {b: bit for _, b, bit in table}
    server = MockServer(args)
    server.start()
    seq = 0

    def order(kind, bolts=None, bit=None):
        nonlocal seq
        seq += 1
        o = build_order(
            args.robot_id, args.task_id, seq, kind, now_ms(), args.equipment, bolts, bit
        )
        w = server.send(o)
        return w, server.report(w)

    ok = True
    try:
        if args.mode == "teleop":
            ok = TeleopTrial(server, args).run()
        elif args.mode == "inspection":
            ok = order("INSPECTION", args.bolts or [b for _, b, _ in table])[1]
        elif args.mode == "return":
            ok = order("RETURN")[1]
        elif args.mode == "maintenance":
            bolts = args.bolts or [table[0][1]]
            bit = args.bit or bit_of.get(bolts[0])
            ok = order("MAINTENANCE", bolts, bit)[1]
        else:  # flow
            w, ok = order("INSPECTION", [b for _, b, _ in table])
            if ok:
                found = [e for e in w.body_events() if e.get("type") == "INSPECTION_RESULT"]
                verdict, by_bit = judge(found, table)
                print(f"== 판정 {verdict} {by_bit or ''}", flush=True)
                for bit, bolts in by_bit.items():
                    w, ok = order("MAINTENANCE", bolts, bit)
                    bad = [
                        e["boltId"]
                        for e in w.body_events()
                        if e.get("type") == "INSPECTION_RESULT" and e.get("robotVerdict") != "OK"
                    ]
                    if not ok or bad:
                        print(f"!! 정비 뒤 확인 실패 {bad} (서버라면 HALTED)", flush=True)
                        ok = False
                        break
                if ok:
                    ok = order("RETURN")[1]
                    final = {"LOOSE": "COMPLETED", "NO_ISSUE": "DISMISSED"}.get(
                        verdict, "ESCALATED"
                    )
                    print(f"== 작업 {args.task_id} {final if ok else 'HALTED'}", flush=True)
    finally:
        server.stop()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

"""실행: `uv run python -m gateway run …`, 기준선: `uv run python -m gateway make-baseline …`.

비밀 값은 인자로 받지 않고 환경 변수로만 받는다.
  GATEWAY_MQTT_PASSWORD   브로커 비밀번호 (설비별 계정, equipment-protocol.md 7장)
  GATEWAY_DEVICE_KEY      HTTP 장치 키 (api.md 9.2, `Authorization: Bearer`)
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import threading
from pathlib import Path

from . import __version__
from .app import Gateway
from .baseline import Baseline
from .calibrate import record_mock_baseline
from .equipment import SerialEquipment
from .mock_equipment import MockEquipment, MockParams
from .mqtt_link import MqttLink
from .protocol import EQUIPMENT_ID_RE
from .store import Store
from .uploader import Uploader

log = logging.getLogger("gateway")


def _env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return v if v else default


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="gateway", description="설비 게이트웨이")
    sub = ap.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="게이트웨이 실행")
    run.add_argument("--equipment-id", default=_env("GATEWAY_EQUIPMENT_ID", "eq-lin-01"))
    run.add_argument(
        "--mqtt-url",
        default=_env("GATEWAY_MQTT_URL", "mqtt://127.0.0.1:1883"),
        help="mqtt://host:1883, ws://host:8083/mqtt, wss://example.com/dev/mqtt",
    )
    run.add_argument(
        "--api-url",
        default=_env("GATEWAY_API_URL", "http://127.0.0.1:8080"),
        help="백엔드 주소. 예: https://example.com/dev",
    )
    run.add_argument("--equipment", choices=("mock", "serial"), default="mock")
    run.add_argument("--serial-port", default=_env("GATEWAY_SERIAL_PORT"))
    run.add_argument("--baseline", default=_env("GATEWAY_BASELINE"), help="기준선 JSON")
    run.add_argument("--data-dir", default=_env("GATEWAY_DATA_DIR", "var"))
    run.add_argument(
        "--mock-loose-after",
        type=float,
        metavar="S",
        help="가짜 설비: 시작 S 초 뒤 모터 브래킷 풀림을 주입한다 (시연용)",
    )
    run.add_argument(
        "--mock-loose-for",
        type=float,
        metavar="S",
        help="가짜 설비: 풀림을 주입하고 S 초 뒤 되돌린다 (수리 흉내). 없으면 계속 풀린 채로 둔다",
    )
    run.add_argument("--log-level", default="INFO")

    mb = sub.add_parser("make-baseline", help="가짜 설비로 기준선 파일 만들기")
    mb.add_argument("--equipment-id", default="eq-lin-01")
    mb.add_argument("--speeds", type=float, nargs="+", default=[1.0, 2.0, 3.0])
    mb.add_argument("--per-direction", type=int, default=8)
    mb.add_argument("--out", required=True)
    return ap


def cmd_run(args) -> int:
    if not EQUIPMENT_ID_RE.match(args.equipment_id):
        log.error("설비 ID 형식이 틀림 (영문 소문자·숫자·-·_, 50자 이하): %s", args.equipment_id)
        return 2
    baseline = Baseline.load(args.baseline) if args.baseline else None
    if baseline is None:
        log.warning("기준선 없음: 점수·단계는 null, RUN 은 NO_BASELINE_SPEED 로 거절된다")
    elif baseline.equipment_id != args.equipment_id:
        log.error("기준선 설비(%s)가 다름", baseline.equipment_id)
        return 2

    if args.equipment == "mock":
        eq = MockEquipment(MockParams())
        if args.mock_loose_after is not None:
            threading.Timer(args.mock_loose_after, eq.inject_loose, (1.0,)).start()
            if args.mock_loose_for is not None:
                fixed_at = args.mock_loose_after + args.mock_loose_for
                threading.Timer(fixed_at, eq.inject_loose, (0.0,)).start()
        elif args.mock_loose_for is not None:
            log.error("--mock-loose-for 는 --mock-loose-after 와 같이 쓴다")
            return 2
    else:
        if not args.serial_port:
            log.error("--serial-port 가 필요함")
            return 2
        eq = SerialEquipment(args.serial_port)

    store = Store(Path(args.data_dir) / f"{args.equipment_id}.sqlite3")
    uploader = Uploader(store, args.api_url, _env("GATEWAY_DEVICE_KEY"))
    link = MqttLink(
        args.mqtt_url,
        args.equipment_id,
        eq.source,
        __version__,
        password=_env("GATEWAY_MQTT_PASSWORD"),
    )
    gw = Gateway(args.equipment_id, eq, store, uploader, link, baseline)

    def on_signal(signum, frame):
        log.info("종료 신호 - OFFLINE 을 보내고 끝낸다")
        gw.stop()

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    gw.run()
    return 0


def cmd_make_baseline(args) -> int:
    bl = record_mock_baseline(args.equipment_id, args.speeds, args.per_direction)
    bl.save(args.out)
    log.info("기준선 %d개 → %s", len(bl.entries), args.out)
    return 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=getattr(args, "log_level", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if args.command == "run":
        return cmd_run(args)
    return cmd_make_baseline(args)


if __name__ == "__main__":
    sys.exit(main())

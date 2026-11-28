#!/usr/bin/env python3
"""ACT v2 시연 연속 녹화 도우미. Enter 두 번으로 녹화 하나.

녹화기(recorder.py, teleop_real.launch.py 가 띄움)의 시작/멈춤 서비스만 부른다. 팔에는 명령을 보내지
않는다 (팔은 조종 화면 터치 이동으로 움직인다). 멈출 때마다 episode.json 을 읽어 손목/머리 영상,
관절 측정값, 관절 목표가 충분히 들어갔는지 보고(demo_check.py), 모자라면 그 녹화를 지우고
다시 찍게 한다.
설비 위치(A~E)마다 4개씩 세고, ~/episodes 에 이미 있는 성공 녹화도 이어서 센다.

RPi (런치는 hardware:=real camera:=true head_camera:=true touch:=true ...):
  source ~/mm/current/robot/rpi/mm_env.sh
  python3 ~/mm/current/robot/rpi/arm/demo_session.py --operator 서진주
"""

import argparse
import json
import os
import shutil
import sys

import rclpy
from mm_interfaces.srv import StartEpisode, StopEpisode
from rclpy.node import Node

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import demo_check as dc  # noqa: E402

TIMEOUT = 5.0  # [s] 서비스 응답 기다림


class Session(Node):
    def __init__(self):
        super().__init__("demo_session")
        self.start_cli = self.create_client(StartEpisode, "recorder/start_episode")
        self.stop_cli = self.create_client(StopEpisode, "recorder/stop_episode")

    def call(self, client, request):
        if not client.wait_for_service(timeout_sec=TIMEOUT):
            return None
        future = client.call_async(request)
        rclpy.spin_until_future_complete(self, future, timeout_sec=TIMEOUT)
        return future.result()


def board(done: dict[str, int], current: str | None) -> str:
    total = sum(done.values())
    goal = dc.PER_POSITION * len(dc.POSITIONS)
    cells = "  ".join(
        f"{'>' if p == current else ' '}{p} {done[p]}/{dc.PER_POSITION}" for p in dc.POSITIONS
    )
    return f"[{total}/{goal}]  {cells}"


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip().lower()
    except EOFError:
        return "q"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--operator", default="", help="조종한 사람 (episode.json 에 남는다)")
    ap.add_argument("--episodes", default="~/episodes", help="녹화기 output_dir")
    args = ap.parse_args()
    episodes = os.path.expanduser(args.episodes)

    rclpy.init()
    node = Session()
    done = dc.count_done(episodes)
    pos = dc.next_position(done)
    print(
        "ACT v2 시연 녹화. 순서: 조종 화면 H -> 볼트 클릭('갈 수 있음') -> 여기서 Enter(녹화 시작)"
    )
    print("  -> 조종 화면에서 스페이스바를 도착할 때까지 -> 여기서 Enter(성공 저장)")
    print("키: Enter 녹화 시작 / p 위치 바꾸기 / q 끝")
    try:
        while pos is not None:
            print(f"\n{board(done, pos)}")
            print(f"설비 위치 {pos} ({dc.POSITIONS[pos]})")
            key = ask("Enter 녹화 시작 / p 위치 / q 끝 > ")
            if key == "q":
                break
            if key == "p":
                choice = ask(f"위치 ({'/'.join(dc.POSITIONS)}) > ").upper()
                if choice in dc.POSITIONS:
                    pos = choice
                continue

            start = node.call(
                node.start_cli,
                StartEpisode.Request(
                    task=dc.TASK, split="train", operator_name=args.operator, notes=f"pos={pos}"
                ),
            )
            if start is None:
                print("녹화기가 응답 안 함 (런치가 떠 있는지, recorder 노드 확인)")
                continue
            if not start.success:
                print(f"녹화 시작 거부: {start.message}")
                print("  (토픽 없음이면 런치에 camera:=true head_camera:=true 가 있는지 확인)")
                continue
            print(f"녹화 중 {start.episode_id}")
            print("  조종 화면에서 스페이스바를 누르고 있다가 도착하면 여기서 Enter")
            key = ask("Enter 성공 저장 / f 실패로 저장 / d 버림 > ")
            outcome = {"f": StopEpisode.Request.FAILURE, "d": StopEpisode.Request.DISCARD}.get(
                key, StopEpisode.Request.SUCCESS
            )
            stop = node.call(node.stop_cli, StopEpisode.Request(outcome=outcome))
            if stop is None or not stop.success:
                reason = "응답 없음" if stop is None else stop.message
                print(f"녹화 멈춤 실패: {reason}. 다시 Enter 로 멈춰 보거나 런치 로그를 확인")
                continue
            if outcome == StopEpisode.Request.DISCARD:
                print("버림 (폴더 지움)")
                continue
            try:
                with open(os.path.join(stop.path, "episode.json"), encoding="utf-8") as f:
                    meta = json.load(f)
            except (OSError, ValueError) as e:
                print(f"episode.json 을 못 읽음: {e}")
                continue
            print(f"저장: {dc.summary(meta)}")
            if outcome != StopEpisode.Request.SUCCESS:
                print("실패로 저장 (학습에는 안 씀)")
                continue
            problems = dc.check_episode(meta)
            if problems:
                print("학습에 못 씀: " + ", ".join(problems))
                if ask("이 녹화를 지울까요? (Enter 지움 / n 남김) > ") != "n":
                    shutil.rmtree(stop.path, ignore_errors=True)
                    print("지움. 같은 위치에서 다시 찍기")
                continue
            done[pos] += 1
            following = dc.next_position(done, pos)
            if following is not None and following != pos:
                print(f"\n위치 {pos} 끝. 설비를 {following} ({dc.POSITIONS[following]}) 로 옮긴다.")
                print(
                    "  옮긴 뒤 머리 카메라에 볼트가 보이고 터치 이동이 '갈 수 있음' 인지 먼저 확인"
                )
            pos = following
        if pos is None:
            print(
                f"\n{board(done, None)}\n20개 다 찍음. 다음: GPU 서버로 가져와 변환 (ai/docs 3-2절)"
            )
    except KeyboardInterrupt:
        print("\n중단")
        result = node.call(node.stop_cli, StopEpisode.Request(outcome=StopEpisode.Request.DISCARD))
        if result is not None and result.success:
            print("녹화 중이던 것은 버림")
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()

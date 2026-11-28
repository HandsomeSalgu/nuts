"""recorder 의 순수 로직 (ROS 없이 테스트한다). recorder.py 가 쓴다.

에피소드 하나 = MCAP 폴더 하나 + 그 안의 episode.json(메타데이터).
변환기(tools/dataset)는 episode.json 으로 출처(sim/real)·학습/평가·성공 여부를 거른다.
"""

import re
from datetime import UTC, datetime

METADATA_FILE = "episode.json"
METADATA_VERSION = 1
SOURCES = ("sim", "real")
SPLITS = ("train", "eval")
OUTCOMES = {0: "success", 1: "failure", 2: "discard"}


def make_episode_id(now: datetime, source: str, task: str) -> str:
    """<UTC 시각>_<source>_<task>. 폴더 이름으로 쓰므로 task 의 특수문자는 _ 로 바꾼다."""
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", task.strip()).strip("_") or "task"
    return f"{now.astimezone(UTC):%Y%m%dT%H%M%SZ}_{source}_{safe}"


def resolve_topics(wanted, graph):
    """원하는 토픽의 타입을 그래프에서 찾는다.

    graph: [(name, [type, ...]), ...] (Node.get_topic_names_and_types 결과)
    반환: ({name: type}, missing[], ambiguous[]) — 타입이 여러 개인 토픽은 기록하지 않는다.
    """
    types = dict(graph)
    found, missing, ambiguous = {}, [], []
    for name in wanted:
        cands = types.get(name, [])
        if not cands:
            missing.append(name)
        elif len(cands) > 1:
            ambiguous.append(name)
        else:
            found[name] = cands[0]
    return found, missing, ambiguous


def subscribe_reliable(publisher_reliabilities) -> bool:
    """모든 발행자가 reliable 이면 reliable 로 받는다. 하나라도 best effort 면 best effort
    (reliable 구독은 best effort 발행자와 연결되지 않는다)."""
    return bool(publisher_reliabilities) and all(publisher_reliabilities)


class Episode:
    """기록 중인 에피소드 하나의 메타데이터와 메시지 수."""

    def __init__(self, episode_id, path, source, task, split, operator, notes, topics, start_ns):
        self.id = episode_id
        self.path = path
        self.meta = {
            "version": METADATA_VERSION,
            "episode_id": episode_id,
            "source": source,
            "task": task,
            "split": split,
            "operator": operator,
            "notes": notes,
            "topics": topics,  # {name: type}
            "start_ns": start_ns,
        }
        self.counts = dict.fromkeys(topics, 0)
        self.last_ns = start_ns  # 마지막으로 기록한 메시지 시각

    def add(self, topic, stamp_ns=None):
        self.counts[topic] += 1
        if stamp_ns is not None:
            self.last_ns = max(self.last_ns, stamp_ns)

    def finish(self, outcome: int, notes: str, stop_ns: int) -> dict:
        # 종료(Ctrl-C) 중에는 시뮬 시계(/clock)가 이미 끊겨 0 을 읽을 수 있다 → 마지막 메시지 시각
        if stop_ns < self.last_ns:
            stop_ns = self.last_ns
        meta = dict(self.meta)
        meta["outcome"] = OUTCOMES[outcome]
        meta["notes"] = "\n".join(n for n in (meta["notes"], notes) if n)
        meta["stop_ns"] = stop_ns
        meta["duration"] = (stop_ns - meta["start_ns"]) / 1e9
        meta["message_counts"] = dict(self.counts)
        return meta


def validate_start(task: str, split: str, source: str):
    """시작 요청 검사. (정리된 split, 오류 문자열)."""
    split = split.strip() or "train"
    if not task.strip():
        return split, "task 가 비어 있음"
    if split not in SPLITS:
        return split, f"split 은 {SPLITS} 중 하나여야 함: {split!r}"
    if source not in SOURCES:
        return split, f"recorder 파라미터 source 는 {SOURCES} 중 하나여야 함: {source!r}"
    return split, ""

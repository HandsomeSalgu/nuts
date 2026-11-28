"""차체 브리지의 순수 로직 (ROS 없이 테스트한다). base_bridge.py 가 쓴다.

- 엔코더 카운터(u16)·MCU 시각(u32 µs) 넘침 이어 붙이기
- MCU 시각 → Pi 시각 (도착 시각 − MCU 시각의 최솟값 = 지연이 가장 작았던 때를 오프셋으로)
- 차동 구동 오도메트리 (software-architecture 4-3: 위치 계산과 보정값은 Pi 한 곳에)
- /cmd_vel (v, w) → 바퀴 목표 각속도
"""

import math
from collections import deque
from dataclasses import dataclass

COUNTER_MOD = 1 << 16  # BASE_ODOM 카운터 u16
CLOCK_MOD = 1 << 32  # MCU µs u32 (약 71.6분)
INT16_MAX = 32767


def counter_delta(prev: int, now: int, mod: int = COUNTER_MOD) -> int:
    """넘침을 고려한 카운터 차이 (한 주기 사이 변화가 mod/2 보다 작다고 본다)."""
    half = mod // 2
    return (now - prev + half) % mod - half


def wrap_angle(a: float) -> float:
    return math.atan2(math.sin(a), math.cos(a))


@dataclass(frozen=True)
class Wheels:
    radius: float  # [m]
    separation: float  # [m] 두 바퀴 접지점 사이
    counts_per_rev: int  # 바퀴 한 바퀴 카운트 (4체배)

    @property
    def metres_per_count(self) -> float:
        return 2.0 * math.pi * self.radius / self.counts_per_rev


class McuClock:
    """MCU µs → Pi 시각 [s].

    도착 시각 − MCU 시각은 (시계 차이 + 전송 지연) 이다. 최근 window 개의 최솟값을 오프셋으로 쓰면
    지연이 가장 짧았던 프레임 기준이 된다 (진동 기준 구현 UtcMapper 와 같은 방법). 창을 두어
    두 시계의 속도 차이(수십 ppm)가 쌓이지 않게 한다.
    """

    def __init__(self, window: int = 500):
        self._offsets: deque[float] = deque(maxlen=window)
        self._prev: int | None = None
        self._wraps = 0

    def reset(self) -> None:
        self._offsets.clear()
        self._prev = None
        self._wraps = 0

    def unwrap(self, t_us: int) -> int | None:
        """u32 µs → 넘침을 이은 µs. MCU 가 다시 켜져 시각이 뒤로 가면 None (호출한 쪽이 reset)."""
        if self._prev is not None and t_us < self._prev:
            if self._prev - t_us > CLOCK_MOD // 2:
                self._wraps += 1
            else:
                return None
        self._prev = t_us
        return t_us + self._wraps * CLOCK_MOD

    def stamp(self, t_us: int, arrival_s: float) -> float:
        """넘침을 이은 MCU µs 와 도착 시각 [s] → 측정 시각 [s]."""
        mcu_s = t_us * 1e-6
        self._offsets.append(arrival_s - mcu_s)
        return mcu_s + min(self._offsets)


@dataclass(frozen=True)
class Pose:
    x: float = 0.0  # [m]
    y: float = 0.0  # [m]
    yaw: float = 0.0  # [rad]
    v: float = 0.0  # [m/s]
    w: float = 0.0  # [rad/s]


class WheelOdometry:
    """BASE_ODOM (카운터 둘 + MCU 시각) → 위치·속도.

    위치는 매 프레임 중점 적분, 속도는 최근 VEL_WINDOW 프레임 사이 차이로 낸다
    (100 Hz 한 프레임의 1 카운트 = 약 0.016 m/s 라 한 프레임 차이는 계단이 크다).
    """

    VEL_WINDOW = 5

    def __init__(self, wheels: Wheels):
        self.wheels = wheels
        self.pose = Pose()
        self._prev: tuple[int, int] | None = None
        self._hist: deque[tuple[float, float, float]] = deque(maxlen=self.VEL_WINDOW + 1)
        self._dist = (0.0, 0.0)  # 바퀴별 누적 거리 [m]

    def reset_baseline(self) -> None:
        """MCU 가 다시 켜졌을 때. 위치는 두고 카운터 기준만 새로 잡는다."""
        self._prev = None
        self._hist.clear()

    def update(self, left: int, right: int, t_s: float) -> Pose | None:
        """카운터와 측정 시각 [s] → 새 위치. 기준을 잡는 첫 프레임은 None."""
        if self._prev is None:
            self._prev = (left, right)
            self._hist.append((t_s, *self._dist))
            return None
        k = self.wheels.metres_per_count
        dl = counter_delta(self._prev[0], left) * k
        dr = counter_delta(self._prev[1], right) * k
        self._prev = (left, right)
        self._dist = (self._dist[0] + dl, self._dist[1] + dr)
        self._hist.append((t_s, *self._dist))

        ds = (dl + dr) / 2.0
        dyaw = (dr - dl) / self.wheels.separation
        mid = self.pose.yaw + dyaw / 2.0
        x = self.pose.x + ds * math.cos(mid)
        y = self.pose.y + ds * math.sin(mid)
        yaw = wrap_angle(self.pose.yaw + dyaw)

        t0, l0, r0 = self._hist[0]
        dt = t_s - t0
        if dt > 0:
            vl, vr = (self._dist[0] - l0) / dt, (self._dist[1] - r0) / dt
            v, w = (vl + vr) / 2.0, (vr - vl) / self.wheels.separation
        else:
            v, w = self.pose.v, self.pose.w
        self.pose = Pose(x, y, yaw, v, w)
        return self.pose


def wheel_targets(v: float, w: float, wheels: Wheels, max_wheel: float) -> tuple[float, float]:
    """(v [m/s], w [rad/s]) → (왼쪽, 오른쪽) 바퀴 각속도 [rad/s].

    한쪽이라도 max_wheel 을 넘으면 두 바퀴를 같은 비율로 줄여 도는 반지름(곡률)을 지킨다.
    """
    half = wheels.separation / 2.0
    left = (v - w * half) / wheels.radius
    right = (v + w * half) / wheels.radius
    scale = max(abs(left), abs(right)) / max_wheel if max_wheel > 0 else 0.0
    if scale > 1.0:
        left, right = left / scale, right / scale
    return left, right


def to_mrad(rad_s: float) -> int:
    """[rad/s] → BASE_CMD 의 mrad/s (i16 범위로 자름)."""
    return max(-INT16_MAX, min(INT16_MAX, round(rad_s * 1000.0)))


def fresh_command(
    now: float, received_at: float | None, cmd: tuple[float, float], timeout: float
) -> tuple[float, float]:
    """마지막 /cmd_vel 이 timeout 보다 오래됐으면 (0, 0).

    ⚠️ 안전 로직 (사람 검토 대상, CLAUDE.md): 조종기·Nav2 가 멈추면 Pi 가 0 을 보내 세운다.
    Pi 자체가 멈추면 펌웨어의 BASE_CMD 타임아웃(CMD_TIMEOUT)이 세운다 (하드웨어 문서 6-2 ①).
    """
    if received_at is None or now - received_at > timeout:
        return 0.0, 0.0
    return cmd

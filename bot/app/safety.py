"""안전 코드와 관련된 요청인지 판단한다 (명세 3.2).

관련되면 이슈에 리뷰 2인 레이블을 붙인다 (PROJ-37).
기준 경로는 .claude/safety-paths.txt 와 맞춘다.
"""

SAFETY_KEYWORDS = (
    "비상정지",
    "비상 정지",
    "estop",
    "e-stop",
    "emergency",
    "watchdog",
    "와치독",
    "모터 제어",
    "motor",
    "상태 전이",
    "state transition",
    "통신 단절",
    "하트비트",
    "heartbeat",
)

RISK_LABEL = "risk-high"


def is_safety_related(text: str) -> bool:
    lowered = text.lower()
    return any(keyword in lowered for keyword in SAFETY_KEYWORDS)

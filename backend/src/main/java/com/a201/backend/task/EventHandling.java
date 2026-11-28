package com.a201.backend.task;

import java.util.Optional;

/** 로봇 보고를 작업에 반영한 결과와, 이어서 로봇에 보낼 지시. */
public record EventHandling(Kind kind, RobotOrder next) {

	public enum Kind {
		/** 기록하고 작업에 반영했다 */
		APPLIED,
		/** 작업이 멈춰 있거나 지난 지시의 보고라 기록만 했다 */
		RECORDED_ONLY,
		/** 모르는 지시·단계이거나 이미 반영한 보고라 무시했다 */
		IGNORED
	}

	static EventHandling applied(RobotOrder next) {
		return new EventHandling(Kind.APPLIED, next);
	}

	static EventHandling recordedOnly() {
		return new EventHandling(Kind.RECORDED_ONLY, null);
	}

	static EventHandling ignored() {
		return new EventHandling(Kind.IGNORED, null);
	}

	public Optional<RobotOrder> nextOrder() {
		return Optional.ofNullable(next);
	}

}

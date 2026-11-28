package com.a201.backend.robot;

/** 원격 조작 세션을 시작하거나 터치 위치를 물을 수 없다 (API 8.6). */
public class TeleopException extends RuntimeException {

	/** API 오류의 code 로 나간다 (ErrorCode) */
	public enum Reason {
		/** 로봇이 연결되어 있지 않거나 서버가 로봇 state 를 받지 못했다 (409) */
		ROBOT_OFFLINE,
		/** 진행 중인 작업이 있다 (409) */
		ROBOT_BUSY,
		/** 다른 세션이 열려 있다 (409) */
		TELEOP_ACTIVE,
		/** 로봇이 세션을 거절했다. {@link #robotReason()} 에 로봇 사유가 있다 (409) */
		TELEOP_REJECTED,
		/** 로봇이 제때 답하지 않았다 (504) */
		ROBOT_NO_RESPONSE
	}

	private final Reason reason;

	private final String robotReason;

	public TeleopException(Reason reason, String message) {
		this(reason, message, null);
	}

	public TeleopException(Reason reason, String message, String robotReason) {
		super(message);
		this.reason = reason;
		this.robotReason = robotReason;
	}

	public Reason reason() {
		return reason;
	}

	/** 로봇이 보낸 거부 사유 (NOT_IDLE, DRIVER_NOT_READY, ARM_POWER_FAILED 등). TELEOP_REJECTED 가 아니면 null */
	public String robotReason() {
		return robotReason;
	}

}

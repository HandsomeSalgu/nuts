package com.a201.backend.task;

/** 같은 설비·이벤트의 작업이 이미 있거나, 로봇이 다른 작업을 맡고 있거나, 지금 로봇에 조작을 보낼 수 없다. */
public class TaskConflictException extends RuntimeException {

	/** 충돌 이유. API 오류의 code 로 그대로 나간다 (ErrorCode). */
	public enum Reason {
		EQUIPMENT_BUSY,
		ROBOT_BUSY,
		ANOMALY_EVENT_USED,
		/** 응답을 기다리는 재개 요청이 이미 있다 (API 4.6) */
		RESUME_PENDING,
		/** 로봇이 연결되어 있지 않거나 서버가 로봇 state 를 받지 못해 재개할 수 없다 (API 4.6) */
		ROBOT_OFFLINE,
		/** 로봇은 지시를 끝냈는데 서버가 결과를 아직 받지 못했거나, 지시의 수락을 기다리고 있다 (API 4.6) */
		ORDER_RESULT_PENDING
	}

	private final Reason reason;

	public TaskConflictException(Reason reason, String message) {
		super(message);
		this.reason = reason;
	}

	public Reason reason() {
		return reason;
	}

}

package com.a201.backend.task;

/** 결과 확인·점검 처리를 이미 남긴 작업에 다시 남기려 했다. 처음 기록을 지키려고 덮어쓰지 않는다. */
public class TaskAlreadyRecordedException extends RuntimeException {

	/** 이미 남긴 것. API 오류의 code 로 그대로 나간다 (ErrorCode). */
	public enum Reason {
		ALREADY_REVIEWED,
		ALREADY_RESOLVED
	}

	private final Reason reason;

	public TaskAlreadyRecordedException(Reason reason, String message) {
		super(message);
		this.reason = reason;
	}

	public Reason reason() {
		return reason;
	}

}

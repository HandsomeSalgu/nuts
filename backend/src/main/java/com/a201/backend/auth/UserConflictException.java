package com.a201.backend.auth;

/** 계정 관리(API 9.4)에서 지금 상태로는 할 수 없는 요청. */
public class UserConflictException extends RuntimeException {

	/** API 오류의 code 로 그대로 나간다 (ErrorCode). */
	public enum Reason {
		GITLAB_USERNAME_TAKEN,
		LAST_ADMIN
	}

	private final Reason reason;

	public UserConflictException(Reason reason, String message) {
		super(message);
		this.reason = reason;
	}

	public Reason reason() {
		return reason;
	}

}

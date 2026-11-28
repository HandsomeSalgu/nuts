package com.a201.backend.auth;

/** 로그인할 수 없는 계정 (API 9.1). GitLab 로그인은 이유를 실패 주소의 error 값으로, 개발용 로그인은 401 로 알린다. */
public class LoginRejectedException extends RuntimeException {

	public enum Reason {
		/** 관리자가 등록하지 않은 GitLab 계정 */
		NOT_REGISTERED,
		/** 꺼진 계정 */
		ACCOUNT_DISABLED
	}

	private final Reason reason;

	public LoginRejectedException(Reason reason, String message) {
		super(message);
		this.reason = reason;
	}

	public Reason reason() {
		return reason;
	}

}

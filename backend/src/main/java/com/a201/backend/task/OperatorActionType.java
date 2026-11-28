package com.a201.backend.task;

/** 운영자 조작 (ERD 5.4 operator_action.action, API 4.5~4.7). */
public enum OperatorActionType {

	/** 중단 */
	STOP("pause"),
	/** 재개. 지시가 끝났으면 즉시 명령 대신 새 지시를 보낸다 */
	RESUME("resume"),
	/** 종료 */
	ABORT("cancel");

	private final String instantAction;

	OperatorActionType(String instantAction) {
		this.instantAction = instantAction;
	}

	/** 지시가 살아 있을 때 로봇에 보내는 즉시 명령 (통신 규격 4.5 actionType) */
	public String instantAction() {
		return instantAction;
	}

}

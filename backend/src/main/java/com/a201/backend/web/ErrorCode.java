package com.a201.backend.web;

import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;

/** API 오류의 code 값. 화면이 이유를 나눠 보여줄 때 쓴다. */
public enum ErrorCode {

	INVALID_REQUEST(HttpStatus.BAD_REQUEST),
	INVALID_EQUIPMENT_ID(HttpStatus.BAD_REQUEST),
	UNAUTHENTICATED(HttpStatus.UNAUTHORIZED),
	FORBIDDEN(HttpStatus.FORBIDDEN),
	NOT_FOUND(HttpStatus.NOT_FOUND),
	TASK_NOT_FOUND(HttpStatus.NOT_FOUND),
	ROBOT_NOT_FOUND(HttpStatus.NOT_FOUND),
	USER_NOT_FOUND(HttpStatus.NOT_FOUND),
	EQUIPMENT_NOT_FOUND(HttpStatus.NOT_FOUND),
	INTERVENTION_NOT_FOUND(HttpStatus.NOT_FOUND),
	METHOD_NOT_ALLOWED(HttpStatus.METHOD_NOT_ALLOWED),
	NOT_ACCEPTABLE(HttpStatus.NOT_ACCEPTABLE),
	UNSUPPORTED_MEDIA_TYPE(HttpStatus.UNSUPPORTED_MEDIA_TYPE),
	EQUIPMENT_BUSY(HttpStatus.CONFLICT),
	ROBOT_BUSY(HttpStatus.CONFLICT),
	ANOMALY_EVENT_USED(HttpStatus.CONFLICT),
	INVALID_TRANSITION(HttpStatus.CONFLICT),
	ALREADY_REVIEWED(HttpStatus.CONFLICT),
	ALREADY_RESOLVED(HttpStatus.CONFLICT),
	GITLAB_USERNAME_TAKEN(HttpStatus.CONFLICT),
	LAST_ADMIN(HttpStatus.CONFLICT),
	EQUIPMENT_ID_TAKEN(HttpStatus.CONFLICT),
	EQUIPMENT_INACTIVE(HttpStatus.CONFLICT),
	EXTERNAL_ID_CONFLICT(HttpStatus.CONFLICT),
	RESUME_PENDING(HttpStatus.CONFLICT),
	ROBOT_OFFLINE(HttpStatus.CONFLICT),
	ORDER_RESULT_PENDING(HttpStatus.CONFLICT),
	TELEOP_ACTIVE(HttpStatus.CONFLICT),
	TELEOP_REJECTED(HttpStatus.CONFLICT),
	INTERNAL_ERROR(HttpStatus.INTERNAL_SERVER_ERROR),
	ROBOT_NO_RESPONSE(HttpStatus.GATEWAY_TIMEOUT),
	VIDEO_NOT_CONFIGURED(HttpStatus.SERVICE_UNAVAILABLE),
	VIDEO_UNREACHABLE(HttpStatus.SERVICE_UNAVAILABLE),
	VIDEO_BUSY(HttpStatus.SERVICE_UNAVAILABLE);

	private final HttpStatus status;

	ErrorCode(HttpStatus status) {
		this.status = status;
	}

	public HttpStatus status() {
		return status;
	}

	/** Spring 이 직접 내는 오류처럼 이유를 따로 모를 때 상태 코드로 정한다. */
	static ErrorCode forStatus(HttpStatusCode status) {
		return switch (status.value()) {
			case 401 -> UNAUTHENTICATED;
			case 403 -> FORBIDDEN;
			case 404 -> NOT_FOUND;
			case 405 -> METHOD_NOT_ALLOWED;
			case 406 -> NOT_ACCEPTABLE;
			case 415 -> UNSUPPORTED_MEDIA_TYPE;
			default -> status.is5xxServerError() ? INTERNAL_ERROR : INVALID_REQUEST;
		};
	}

}

package com.a201.backend.robot;

/** 로봇 메시지의 형식이나 값이 규격(통신 규격 4장)과 맞지 않아 처리할 수 없다. 받은 쪽은 로그만 남기고 버린다. */
class InvalidRobotMessageException extends RuntimeException {

	InvalidRobotMessageException(String message) {
		super(message);
	}

	InvalidRobotMessageException(String message, Throwable cause) {
		super(message, cause);
	}

}

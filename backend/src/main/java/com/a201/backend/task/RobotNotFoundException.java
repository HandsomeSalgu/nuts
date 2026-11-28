package com.a201.backend.task;

public class RobotNotFoundException extends RuntimeException {

	public RobotNotFoundException(String robotId) {
		super("로봇 " + robotId + " 이 없다");
	}

}

package com.a201.backend.metrics;

public class InterventionNotFoundException extends RuntimeException {

	public InterventionNotFoundException(long taskId, long interventionId) {
		super("작업 " + taskId + " 에 서버 밖 개입 기록 " + interventionId + " 이 없다");
	}

}

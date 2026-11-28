package com.a201.backend.task;

/** 상태 전이 표에 없는 전이를 시도했다. */
public class InvalidTaskTransitionException extends IllegalStateException {

	public InvalidTaskTransitionException(Long taskId, TaskStatus from, String operation) {
		super("작업 " + taskId + " 은 " + from + " 상태라 " + operation + " 할 수 없다");
	}

}

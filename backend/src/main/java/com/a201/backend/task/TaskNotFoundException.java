package com.a201.backend.task;

public class TaskNotFoundException extends RuntimeException {

	public TaskNotFoundException(long taskId) {
		super("작업 " + taskId + " 이 없다");
	}

}

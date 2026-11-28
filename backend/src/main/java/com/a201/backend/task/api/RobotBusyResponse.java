package com.a201.backend.task.api;

import com.a201.backend.task.TaskStatus;

/**
 * 로봇이 작업 중인지. 작업 중이 아니면 taskId·taskStatus 는 비어 있다.
 *
 * @param busy RUNNING 이나 HALTED 작업을 맡고 있으면 true
 */
public record RobotBusyResponse(String robotId, boolean busy, Long taskId, TaskStatus taskStatus) {

}

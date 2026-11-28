package com.a201.backend.task.api;

import static com.a201.backend.task.api.TaskResponse.kst;

import java.time.OffsetDateTime;

import com.a201.backend.robot.RobotEventLog;
import com.a201.backend.robot.RobotEventLogType;

/**
 * 로봇 연결·정지·고장 기록 1건 (API 8.3).
 *
 * @param taskId 그때 그 로봇이 맡고 있던 작업. 없으면 null
 * @param detail 받은 연결 상태, 정지 source, 고장 "{level} {code}: {detail}"
 */
record RobotEventResponse(long id, RobotEventLogType type, Long taskId, OffsetDateTime occurredAt,
		OffsetDateTime receivedAt, String detail) {

	static RobotEventResponse from(RobotEventLog event) {
		return new RobotEventResponse(event.getId(), event.getType(), event.getTaskId(), kst(event.getOccurredAt()),
				kst(event.getReceivedAt()), event.getDetail());
	}

}

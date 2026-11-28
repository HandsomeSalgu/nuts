package com.a201.backend.task.api;

import static com.a201.backend.task.api.TaskResponse.kst;

import java.time.OffsetDateTime;

import com.a201.backend.task.OperatorActionResult;
import com.a201.backend.task.OperatorActionType;
import com.a201.backend.task.OperatorRequest;
import com.a201.backend.task.TaskStatus;

/**
 * 중단·재개 요청을 받았다 (API 4.5, 4.6, 202). 로봇의 응답은 관제 operator_action.updated 로 알린다 (API 10.2).
 *
 * @param result     로봇에 보냈으면 PENDING, 보낼 것이 없었으면 NOT_SENT
 * @param taskStatus 요청을 기록한 뒤의 작업 상태
 */
public record OperatorActionResponse(long operatorActionId, long taskId, OperatorActionType action,
		OperatorActionResult result, OffsetDateTime requestedAt, TaskStatus taskStatus) {

	static OperatorActionResponse from(OperatorRequest request) {
		return new OperatorActionResponse(request.operatorActionId(), request.taskId(), request.action(),
				request.result(), kst(request.requestedAt()), request.taskStatus());
	}

}

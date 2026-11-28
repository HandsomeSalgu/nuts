package com.a201.backend.task;

import java.time.Instant;

/**
 * 운영자 조작을 기록한 결과 (API 4.5~4.7). 커밋한 뒤 부른 쪽이 로봇에 보낼 것을 담는다.
 *
 * @param result        로봇에 보냈으면 PENDING, 보낼 것이 없었으면 NOT_SENT
 * @param taskStatus    조작을 기록한 뒤의 작업 상태
 * @param instantAction 보낼 즉시 명령 (pause, resume, cancel). 없으면 null
 * @param order         재개로 보낼 새 지시. 없으면 null
 */
public record OperatorRequest(long operatorActionId, long taskId, String robotId, OperatorActionType action,
		OperatorActionResult result, Instant requestedAt, TaskStatus taskStatus, String instantAction,
		RobotOrder order) {

	static OperatorRequest of(Task task, OperatorAction action, RobotOrder order) {
		String instantAction = action.awaitsInstantAction() ? action.getAction().instantAction() : null;
		return new OperatorRequest(action.getId(), task.getId(), task.getRobotId(), action.getAction(),
				action.getResult(), action.getRequestedAt(), task.getStatus(), instantAction, order);
	}

	/** 즉시 명령 ID (통신 규격 4.5 actionId) */
	public String actionId() {
		return OperatorAction.actionId(operatorActionId);
	}

}

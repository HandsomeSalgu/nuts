package com.a201.backend.task;

/**
 * 운영자 조작의 결과가 정해졌다 (ACCEPTED, REJECTED, NO_ACK, NOT_SENT). 관제 실시간 전송이 커밋된 뒤
 * operator_action.updated 로 그대로 보낸다 (API 10.2).
 *
 * @param source       운영자 요청인지, 서버가 보낸 pause 인지
 * @param rejectReason 로봇의 거부 이유. 거부가 아니면 null
 */
public record OperatorActionChanged(long operatorActionId, long taskId, OperatorActionType action,
		OperatorActionSource source, OperatorActionResult result, String rejectReason) {

	static OperatorActionChanged of(OperatorAction action) {
		return new OperatorActionChanged(action.getId(), action.getTaskId(), action.getAction(), action.getSource(),
				action.getResult(), action.getRejectReason());
	}

}

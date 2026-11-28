package com.a201.backend.task;

/**
 * 보냈고 아직 결과가 없는 즉시 명령 (operator_action.result = PENDING). 응답 없음을 판단할 때 쓴다 (통신 규격 6.1).
 *
 * @param action 조작 종류. 운영자 pause 가 응답 없음이면 서버가 한 번 더 보낼지 본다 (API 4.5)
 * @param source 운영자 요청인지, 서버가 보낸 pause 인지
 */
public record SentInstantAction(long operatorActionId, String robotId, OperatorActionType action,
		OperatorActionSource source) {

	/** 즉시 명령 ID (통신 규격 4.5 actionId) */
	public String actionId() {
		return OperatorAction.actionId(operatorActionId);
	}

	/** 운영자가 보낸 pause 인지 */
	public boolean operatorPause() {
		return action == OperatorActionType.STOP && source == OperatorActionSource.OPERATOR;
	}

}

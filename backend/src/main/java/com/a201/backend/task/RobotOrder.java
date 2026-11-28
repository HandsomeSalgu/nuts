package com.a201.backend.task;

import java.util.List;
import java.util.Map;

/**
 * 로봇에 보낼 지시 (통신 규격 4.4 order). MQTT 메시지로 바꿔 보내는 것은 #137 이 한다.
 *
 * @param equipmentId 대상 설비. 복귀 지시는 null
 * @param bitId       정비 지시에 쓸 비트. 점검·복귀 지시는 null
 */
public record RobotOrder(
		String orderId,
		String workOrderId,
		OrderType orderType,
		String equipmentId,
		String bitId,
		List<Step> steps) {

	/**
	 * 지시 안의 단계.
	 *
	 * @param seq    지시 안에서 1부터
	 * @param params 통신 규격 5.2 의 params. 키는 camelCase 다
	 */
	public record Step(int seq, StepType action, Map<String, Object> params) {

	}

}

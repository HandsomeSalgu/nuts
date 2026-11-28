package com.a201.backend.task;

import java.util.Objects;

/**
 * 로봇이 볼트 하나를 체결한 결과 (통신 규격 4.3 FASTEN_RESULT).
 * 볼트 ID 는 설비 ID 와 같은 규칙으로 정규화한다.
 *
 * @param revolutions 누적 회전수
 * @param stopReason  체결이 멈춘 이유 (부하 포화, 시간 초과)
 */
public record FastenReport(String boltId, String bitId, Float revolutions, String stopReason, FastenResult result) {

	public FastenReport {
		Objects.requireNonNull(result, "result");
		boltId = EquipmentIds.normalizeBoltId(boltId);
	}

}

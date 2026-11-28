package com.a201.backend.anomaly.api;

import static com.a201.backend.task.api.TaskResponse.kst;

import java.time.OffsetDateTime;
import java.util.Map;

import com.a201.backend.anomaly.AnomalyDisposition;
import com.a201.backend.anomaly.AnomalyEvent;
import com.a201.backend.equipment.MeasurementSource;
import com.a201.backend.equipment.VibrationLevel;

/**
 * 이상 이벤트 목록 항목 (API 7.2, 10.2 anomaly.created). 7.1 요청 필드에 서버가 정한 값을 더한다.
 *
 * @param clearedAt 이상 구간이 끝난 시각. 아직이면 null
 * @param taskId    이 이벤트로 만든 작업. 없으면 null
 */
public record AnomalyEventResponse(
		long id,
		String externalId,
		String equipmentId,
		OffsetDateTime detectedAt,
		VibrationLevel level,
		MeasurementSource source,
		Map<String, Object> detail,
		OffsetDateTime receivedAt,
		AnomalyDisposition disposition,
		OffsetDateTime clearedAt,
		Long taskId) {

	public static AnomalyEventResponse from(AnomalyEvent event, Long taskId) {
		return new AnomalyEventResponse(event.getId(), event.getExternalId(), event.getEquipmentId(),
				kst(event.getDetectedAt()), event.getLevel(), event.getSource(), event.getDetail(),
				kst(event.getReceivedAt()), event.getDisposition(), kst(event.getClearedAt()), taskId);
	}

}

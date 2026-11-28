package com.a201.backend.task.api;

import jakarta.validation.constraints.NotBlank;

/**
 * 작업 생성 요청. 이상 이벤트 수신이 붙기 전에는 운영자·시연용으로 직접 만든다.
 *
 * @param equipmentId    설비 ID. 형식 확인과 정규화는 서비스가 한다 (EquipmentIds)
 * @param anomalyEventId 원인 이상 이벤트 (FR-05). 직접 만들 때는 비워 둔다
 */
public record CreateTaskRequest(
		@NotBlank String equipmentId,
		Long anomalyEventId) {

}

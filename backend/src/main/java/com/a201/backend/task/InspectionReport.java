package com.a201.backend.task;

import java.util.Objects;

/**
 * 로봇이 볼트 하나를 확인한 결과 (통신 규격 4.3 INSPECTION_RESULT).
 * 볼트 ID 는 설비 ID 와 같은 규칙으로 정규화한다. 로봇이 대문자로 보내도 등록부의 볼트와 맞는다.
 *
 * @param evidenceUrl 근거 이미지 주소. 이미지는 HTTP 로 따로 올라온다
 */
public record InspectionReport(String boltId, TorqueMark torqueMark, RobotVerdict robotVerdict, String evidenceUrl) {

	public InspectionReport {
		Objects.requireNonNull(robotVerdict, "robotVerdict");
		boltId = EquipmentIds.normalizeBoltId(boltId);
	}

}

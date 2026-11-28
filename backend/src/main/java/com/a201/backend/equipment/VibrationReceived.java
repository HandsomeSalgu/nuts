package com.a201.backend.equipment;

import java.time.Instant;

/**
 * 진동 요약 묶음을 받았다 (API 6.4). 이상 이벤트 쪽이 이상 구간이 끝났는지 본다 (ERD E-3).
 *
 * @param allNormal  받은 샘플이 모두 NORMAL 이다. 게이트웨이는 한 등속 구간의 센서 샘플을 함께 보낸다
 * @param measuredAt 받은 샘플 중 가장 늦은 측정 시각
 */
public record VibrationReceived(String equipmentId, boolean allNormal, Instant measuredAt) {

}

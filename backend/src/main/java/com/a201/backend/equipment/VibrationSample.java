package com.a201.backend.equipment;

import java.time.Instant;
import java.util.Map;

/**
 * 진동 요약 하나 (API 6.4 samples 항목). 센서 하나의 등속 구간 하나다.
 *
 * @param measuredAt 분석 구간이 끝난 시각
 * @param level      판정 단계. 기준선이 없으면 null
 * @param direction  "+" 또는 "-"
 * @param features   그래프·판정용 요약 값. 형식을 서버가 따지지 않고 그대로 저장한다 (ERD 8장 "아직 형식이 없는 값")
 */
public record VibrationSample(String sensorId, Instant measuredAt, MeasurementSource source, VibrationLevel level,
		double shaftRps, String direction, Map<String, Object> features) {

}

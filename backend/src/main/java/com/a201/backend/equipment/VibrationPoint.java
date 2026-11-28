package com.a201.backend.equipment;

import java.time.Instant;

/**
 * 진동 그래프의 점 하나 (API 6.5, 10.2 equipment.vibration 의 samples). features 중 그래프에 그리는 값만 담는다.
 *
 * @param accRmsTotal  세 축을 합친 가속도 RMS (m/s²). 없으면 null
 * @param anomalyScore 기준선 대비 이상 점수. 기준선이 없으면 null
 * @param threshold    판정에 쓴 임계값. 게이트웨이가 보낸 값 그대로이고 없으면 null
 */
public record VibrationPoint(String sensorId, Instant measuredAt, MeasurementSource source, VibrationLevel level,
		double shaftRps, String direction, Double accRmsTotal, Double anomalyScore, Double threshold) {

	/**
	 * 받은 진동 요약에서 그래프에 그리는 값만 꺼낸다. 저장한 것을 읽을 때({@link VibrationRecords#history})와
	 * 같게, 키가 없거나 값이 숫자가 아니면 null 이다.
	 */
	static VibrationPoint of(VibrationSample sample) {
		return new VibrationPoint(sample.sensorId(), sample.measuredAt(), sample.source(), sample.level(),
				sample.shaftRps(), sample.direction(), number(sample.features().get("acc_rms_total")),
				number(sample.features().get("anomaly_score")), number(sample.features().get("threshold")));
	}

	private static Double number(Object value) {
		return value instanceof Number number ? number.doubleValue() : null;
	}

}

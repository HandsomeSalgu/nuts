package com.a201.backend.equipment;

import static com.a201.backend.task.api.TaskResponse.kst;

import java.time.OffsetDateTime;

/**
 * 진동 그래프의 점 하나가 밖으로 나가는 모양. 진동 기록(API 6.5)의 samples 항목과
 * 관제 메시지 equipment.vibration(API 10.2)의 samples 항목이 같이 쓴다.
 */
public record VibrationPointView(String sensorId, OffsetDateTime measuredAt, MeasurementSource source,
		VibrationLevel level, OperatingView operating, Features features) {

	public static VibrationPointView from(VibrationPoint point) {
		return new VibrationPointView(point.sensorId(), kst(point.measuredAt()), point.source(), point.level(),
				new OperatingView(point.shaftRps(), point.direction()),
				new Features(point.accRmsTotal(), point.anomalyScore(), point.threshold()));
	}

	/**
	 * @param shaftRps  축 회전 속도 (회전/초)
	 * @param direction "+" 또는 "-"
	 */
	public record OperatingView(double shaftRps, String direction) {

	}

	/**
	 * 그래프에 그리는 값만 담는다.
	 *
	 * @param accRmsTotal  세 축을 합친 가속도 RMS (m/s²)
	 * @param anomalyScore 기준선 대비 이상 점수. 기준선이 없으면 null
	 * @param threshold    판정에 쓴 임계값. 없으면 null
	 */
	public record Features(Double accRmsTotal, Double anomalyScore, Double threshold) {

	}

}

package com.a201.backend.equipment;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Instant;
import java.time.ZoneOffset;
import java.util.HashMap;
import java.util.Map;

import org.junit.jupiter.api.Test;

/**
 * 받은 진동 요약에서 그래프의 점을 만든다 (API 10.2 equipment.vibration 의 samples).
 */
class VibrationPointTest {

	private static final Instant T0 = Instant.parse("2026-11-12T01:00:00Z");

	@Test
	void takesOnlyGraphValuesFromFeatures() {
		Map<String, Object> features = Map.of("acc_rms_total", 0.61, "anomaly_score", 3.4, "threshold", 3,
				"axis_share", Map.of("x", 0.8), "baseline_id", "bl-1");

		VibrationPoint point = VibrationPoint.of(sample(VibrationLevel.WARNING, features));

		assertThat(point).isEqualTo(new VibrationPoint("S_A", T0, MeasurementSource.REAL, VibrationLevel.WARNING, 2.0,
				"+", 0.61, 3.4, 3.0));
	}

	@Test
	void missingOrNonNumericValueIsNull() {
		Map<String, Object> features = new HashMap<>();
		features.put("acc_rms_total", "0.61");
		features.put("anomaly_score", null);

		VibrationPoint point = VibrationPoint.of(sample(null, features));

		assertThat(point.accRmsTotal()).isNull();
		assertThat(point.anomalyScore()).isNull();
		assertThat(point.threshold()).isNull();
		assertThat(point.level()).isNull();
	}

	@Test
	void viewShowsTimeInKstAndGroupsValues() {
		VibrationPointView view = VibrationPointView
			.from(new VibrationPoint("S_B", T0, MeasurementSource.MOCK, VibrationLevel.NORMAL, 1.5, "-", 0.4, 1.0, null));

		assertThat(view.sensorId()).isEqualTo("S_B");
		assertThat(view.measuredAt().toInstant()).isEqualTo(T0);
		assertThat(view.measuredAt().getOffset()).isEqualTo(ZoneOffset.ofHours(9));
		assertThat(view.operating()).isEqualTo(new VibrationPointView.OperatingView(1.5, "-"));
		assertThat(view.features()).isEqualTo(new VibrationPointView.Features(0.4, 1.0, null));
	}

	private static VibrationSample sample(VibrationLevel level, Map<String, Object> features) {
		return new VibrationSample("S_A", T0, MeasurementSource.REAL, level, 2.0, "+", features);
	}

}

package com.a201.backend.equipment;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.Test;

import com.a201.backend.equipment.VibrationLatest.Vibration;

class VibrationLatestTest {

	private static final Instant T0 = Instant.parse("2026-11-05T01:00:00Z");

	@Test
	void normalSamplesAreStoredEveryTenSecondsPerSensor() {
		VibrationLatest latest = new VibrationLatest();

		assertThat(latest.shouldStore("eq", sample("S_A", T0, VibrationLevel.NORMAL))).isTrue();
		assertThat(latest.shouldStore("eq", sample("S_A", T0.plusSeconds(9), VibrationLevel.NORMAL))).isFalse();
		assertThat(latest.shouldStore("eq", sample("S_B", T0.plusSeconds(9), VibrationLevel.NORMAL))).isTrue();
		assertThat(latest.shouldStore("eq", sample("S_A", T0.plusSeconds(10), VibrationLevel.NORMAL))).isTrue();
		assertThat(latest.shouldStore("eq", sample("S_A", T0.plusSeconds(11), VibrationLevel.WARNING))).isTrue();
		assertThat(latest.shouldStore("eq", sample("S_A", T0.plusSeconds(12), null))).isTrue();
	}

	@Test
	void olderMeasurementDoesNotReplaceLatest() {
		VibrationLatest latest = new VibrationLatest();
		latest.update("eq", new Vibration(VibrationLevel.WARNING, T0.plusSeconds(5)));
		latest.update("eq", new Vibration(VibrationLevel.NORMAL, T0));

		assertThat(latest.of("eq")).contains(new Vibration(VibrationLevel.WARNING, T0.plusSeconds(5)));
		assertThat(latest.of("other")).isEmpty();
	}

	@Test
	void thinKeepsLastPointOfEachBucket() {
		List<VibrationPoint> points = new ArrayList<>();
		for (int i = 0; i < 10; i++) {
			points.add(point(T0.plusSeconds(i * 10L)));
		}

		List<VibrationPoint> thinned = VibrationService.thin(points, T0, T0.plusSeconds(100), 5);

		assertThat(thinned).extracting(VibrationPoint::measuredAt)
			.containsExactly(T0.plusSeconds(10), T0.plusSeconds(30), T0.plusSeconds(50), T0.plusSeconds(70),
					T0.plusSeconds(90));
		assertThat(VibrationService.thin(points, T0, T0.plusSeconds(100), 10)).hasSize(10);
	}

	private static VibrationSample sample(String sensor, Instant at, VibrationLevel level) {
		return new VibrationSample(sensor, at, MeasurementSource.MOCK, level, 2.0, "+", Map.of());
	}

	private static VibrationPoint point(Instant at) {
		return new VibrationPoint("S_A", at, MeasurementSource.MOCK, VibrationLevel.NORMAL, 2.0, "+", 0.4, 1.0, 3.0);
	}

}

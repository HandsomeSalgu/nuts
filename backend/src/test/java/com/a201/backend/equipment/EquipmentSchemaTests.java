package com.a201.backend.equipment;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.Arrays;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;

import com.a201.backend.TestcontainersConfiguration;
import com.a201.backend.anomaly.AnomalyDisposition;

/** V9 마이그레이션의 값 목록(CHECK)이 Java enum 과 같은지 (ERD 8장). */
@Import(TestcontainersConfiguration.class)
@SpringBootTest
class EquipmentSchemaTests {

	private static final Pattern QUOTED = Pattern.compile("'([A-Z_]+)'");

	@Autowired
	JdbcTemplate jdbc;

	@Test
	void checkConstraintsListEveryEnumValue() {
		assertCheck("equipment_target_target_type_check", TargetType.class);
		assertCheck("vibration_sample_source_check", MeasurementSource.class);
		assertCheck("vibration_sample_level_check", VibrationLevel.class);
		assertCheck("anomaly_event_level_check", VibrationLevel.class);
		assertCheck("anomaly_event_source_check", MeasurementSource.class);
		assertCheck("anomaly_event_disposition_check", AnomalyDisposition.class);
	}

	private void assertCheck(String constraint, Class<? extends Enum<?>> type) {
		String definition = jdbc.queryForObject("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = ?",
				String.class, constraint);
		Matcher matcher = QUOTED.matcher(definition);
		Set<String> values = new java.util.HashSet<>();
		while (matcher.find()) {
			values.add(matcher.group(1));
		}
		Set<String> expected = Arrays.stream(type.getEnumConstants()).map(Enum::name).collect(Collectors.toSet());
		assertThat(values).as(constraint).isEqualTo(expected);
	}

}

package com.a201.backend.equipment;

import java.sql.Timestamp;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import tools.jackson.databind.json.JsonMapper;

/**
 * vibration_sample 저장과 조회 (ERD 4.3). 재전송은 PK 로 무시하고(ON CONFLICT DO NOTHING),
 * 그래프 조회는 features 에서 그릴 값만 꺼내므로 JPA 대신 SQL 로 한다.
 */
@Repository
class VibrationRecords {

	private final JdbcTemplate jdbc;

	private final JsonMapper json;

	VibrationRecords(JdbcTemplate jdbc, JsonMapper json) {
		this.jdbc = jdbc;
		this.json = json;
	}

	/** @return 새로 저장했으면 true, 같은 (설비, 측정 시각, 센서)가 이미 있으면 false */
	boolean insert(String equipmentId, VibrationSample sample, Instant receivedAt) {
		int rows = jdbc.update("""
				INSERT INTO vibration_sample (equipment_id, measured_at, sensor_id, source, level, shaft_rps, direction,
				                              features, received_at)
				VALUES (?, ?, ?, ?, ?, ?, ?, CAST(? AS JSONB), ?)
				ON CONFLICT DO NOTHING
				""", equipmentId, Timestamp.from(sample.measuredAt()), sample.sensorId(), sample.source().name(),
				sample.level() == null ? null : sample.level().name(), sample.shaftRps(), sample.direction(),
				json.writeValueAsString(sample.features()), Timestamp.from(receivedAt));
		return rows == 1;
	}

	/**
	 * 시간 범위의 기록을 센서·측정 시각 순으로. features 에서는 그래프에 그리는 값만 꺼낸다 (API 6.5).
	 *
	 * @param sensorId null 이면 모든 센서
	 */
	List<VibrationPoint> history(String equipmentId, Instant from, Instant to, String sensorId) {
		StringBuilder sql = new StringBuilder("""
				SELECT sensor_id, measured_at, source, level, shaft_rps, direction,
				       features -> 'acc_rms_total' AS acc_rms_total,
				       features -> 'anomaly_score' AS anomaly_score,
				       features -> 'threshold' AS threshold
				FROM vibration_sample
				WHERE equipment_id = ? AND measured_at >= ? AND measured_at <= ?
				""");
		List<Object> args = new ArrayList<>(List.of(equipmentId, Timestamp.from(from), Timestamp.from(to)));
		if (sensorId != null) {
			sql.append(" AND sensor_id = ?");
			args.add(sensorId);
		}
		sql.append(" ORDER BY sensor_id, measured_at");
		return jdbc.query(sql.toString(), (row, n) -> new VibrationPoint(row.getString("sensor_id"),
				row.getTimestamp("measured_at").toInstant(), MeasurementSource.valueOf(row.getString("source")),
				row.getString("level") == null ? null : VibrationLevel.valueOf(row.getString("level")),
				row.getDouble("shaft_rps"), row.getString("direction"), number(row.getString("acc_rms_total")),
				number(row.getString("anomaly_score")), number(row.getString("threshold"))), args.toArray());
	}

	/** JSON 값을 숫자로. 키가 없거나 null 이거나 숫자가 아니면 null */
	private static Double number(String jsonValue) {
		if (jsonValue == null) {
			return null;
		}
		try {
			return Double.valueOf(jsonValue);
		}
		catch (NumberFormatException e) {
			return null;
		}
	}

}

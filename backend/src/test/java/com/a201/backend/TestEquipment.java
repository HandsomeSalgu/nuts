package com.a201.backend;

import java.sql.Timestamp;
import java.time.Instant;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;

/**
 * 작업 테스트용 설비·이상 이벤트. 작업은 등록된 설비와 있는 이상 이벤트만 가리킨다 (V11 외래키).
 * 테스트 DB 는 테스트끼리 같이 쓰므로 이미 있으면 그대로 둔다.
 */
public final class TestEquipment {

	private TestEquipment() {
	}

	/** @return equipmentId 그대로. 정규화한 ID(소문자)를 넘긴다 */
	public static String register(JdbcTemplate jdbc, String equipmentId) {
		jdbc.update("INSERT INTO equipment (id, name, created_at) VALUES (?, ?, now()) ON CONFLICT (id) DO NOTHING",
				equipmentId, "테스트 " + equipmentId);
		return equipmentId;
	}

	/** 등록한 새 설비 ID (eq-xxxxxxxx) */
	public static String registerNew(JdbcTemplate jdbc) {
		return register(jdbc, "eq-" + UUID.randomUUID().toString().substring(0, 8));
	}

	/** 작업을 만들지 않은 이상 이벤트 하나. 설비도 등록한다 */
	public static long anomalyEvent(JdbcTemplate jdbc, String equipmentId) {
		register(jdbc, equipmentId);
		Timestamp now = Timestamp.from(Instant.now());
		return jdbc.queryForObject("""
				INSERT INTO anomaly_event (equipment_id, external_id, level, source, disposition, detected_at, received_at)
				VALUES (?, ?, 'CRITICAL', 'MOCK', 'NO_TASK', ?, ?) RETURNING id""", Long.class, equipmentId,
				UUID.randomUUID().toString(), now, now);
	}

}

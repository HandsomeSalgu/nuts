package com.a201.backend.equipment;

import java.util.HashMap;
import java.util.Map;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

/**
 * 설비마다 끝나지 않은 작업 (API 6.1 open_task). 설비당 하나뿐이다 (task_unfinished_equipment_uk).
 * 작업 쪽 코드를 바꾸지 않으려고 같은 DB 를 읽기만 한다.
 */
@Component
public class OpenTasks {

	private final JdbcTemplate jdbc;

	OpenTasks(JdbcTemplate jdbc) {
		this.jdbc = jdbc;
	}

	/** 설비 ID → 끝나지 않은 작업. 없는 설비는 키가 없다 */
	public Map<String, OpenTask> byEquipment() {
		Map<String, OpenTask> open = new HashMap<>();
		jdbc.query("SELECT equipment_id, id, status FROM task WHERE status IN ('PENDING', 'RUNNING', 'HALTED')",
				row -> {
					open.put(row.getString("equipment_id"), new OpenTask(row.getLong("id"), row.getString("status")));
				});
		return open;
	}

	public OpenTask of(String equipmentId) {
		return jdbc.query("SELECT id, status FROM task WHERE equipment_id = ? AND status IN ('PENDING', 'RUNNING', 'HALTED')",
				(row, n) -> new OpenTask(row.getLong("id"), row.getString("status")), equipmentId)
			.stream()
			.findFirst()
			.orElse(null);
	}

	/** @param status task 의 상태 (PENDING, RUNNING, HALTED) */
	public record OpenTask(long id, String status) {

	}

}

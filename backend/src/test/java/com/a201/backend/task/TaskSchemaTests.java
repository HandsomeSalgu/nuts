package com.a201.backend.task;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.Arrays;
import java.util.Collection;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Import;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;

import com.a201.backend.TestEquipment;
import com.a201.backend.TestLogin;
import com.a201.backend.TestcontainersConfiguration;
import com.a201.backend.auth.AppUser;
import com.a201.backend.auth.Role;
import com.a201.backend.metrics.Intervention;
import com.a201.backend.metrics.InterventionPhase;
import com.a201.backend.metrics.InterventionType;
import com.a201.backend.robot.RobotEventLog;
import com.a201.backend.robot.RobotEventLogType;
import com.a201.backend.robot.RobotEventType;

/** 마이그레이션(V2~V8)의 값 목록·제약·칼럼 길이가 Java 쪽 정의와 어긋나지 않는지 확인한다. */
@Import(TestcontainersConfiguration.class)
@SpringBootTest
class TaskSchemaTests {

	private static final Pattern QUOTED = Pattern.compile("'([A-Z_]+)'");

	@Autowired
	JdbcTemplate jdbcTemplate;

	@Autowired
	TaskService taskService;

	@Test
	void checkConstraintsListEveryEnumValue() {
		assertCheckMatches("task", "status", TaskStatus.class);
		assertCheckMatches("task", "inspection_verdict", InspectionVerdict.class);
		assertCheckMatches("task", "halt_reason", FailureCode.class);
		assertCheckMatches("task", "server_stage", ServerStage.class);
		assertCheckMatches("task_step", "step", StepType.class);
		assertCheckMatches("task_step", "order_type", OrderType.class);
		assertCheckMatches("task_step", "status", StepStatus.class);
		assertCheckMatches("task_step_attempt", "outcome", StepOutcome.class);
		assertCheckMatches("task_step_attempt", "failure_code", FailureCode.class);
		assertCheckMatches("task_step_attempt", "halt_reason", FailureCode.class);
		assertCheckMatches("task_order", "order_type", OrderType.class);
		assertCheckMatches("task_order", "status", OrderStatus.class);
		assertCheckMatches("task_order", "failure_code", FailureCode.class);
		assertCheckMatches("task_bolt", "torque_mark", TorqueMark.class);
		assertCheckMatches("task_bolt", "robot_verdict", RobotVerdict.class);
		assertCheckMatches("task_bolt", "fasten_result", FastenResult.class);
		assertCheckMatches("task_bolt", "recheck_verdict", RobotVerdict.class);
		assertCheckMatches("task_status_change", "from_status", TaskStatus.class);
		assertCheckMatches("task_status_change", "to_status", TaskStatus.class);
		assertCheckMatches("task_status_change", "reason", FailureCode.class);
		assertCheckMatches("received_robot_event", "type", RobotEventType.class);
		assertCheckMatches("app_user", "role", Role.class);
		assertCheckMatches("operator_action", "action", OperatorActionType.class);
		assertCheckMatches("operator_action", "result", OperatorActionResult.class);
		assertCheckMatches("operator_action", "source", OperatorActionSource.class);
		assertCheckMatches("robot_event", "type", RobotEventLogType.class);
		assertCheckMatches("task_intervention", "phase", InterventionPhase.class);
		assertCheckMatches("task_intervention", "type", InterventionType.class);
	}

	@Test
	void partialUniqueIndexesMatchStatusSets() {
		assertThat(quoted(indexDefinition(TaskService.UNFINISHED_EQUIPMENT_UK))).isEqualTo(names(TaskStatus.UNFINISHED));
		assertThat(quoted(indexDefinition(TaskService.IN_PROGRESS_ROBOT_UK))).isEqualTo(names(TaskStatus.IN_PROGRESS));
		assertThat(indexDefinition(TaskService.ANOMALY_EVENT_UK)).contains("UNIQUE").contains("(anomaly_event_id)");
		assertThat(quoted(indexDefinition(TaskService.PENDING_RESUME_UK)))
			.isEqualTo(Set.of(OperatorActionType.RESUME.name(), OperatorActionResult.PENDING.name()));
	}

	/** 검증하거나 자르는 길이가 칼럼보다 길면 저장할 때 DB 오류로 보고 전체가 롤백된다 */
	@Test
	void columnLengthsMatchJavaLimits() {
		assertLength("task", "equipment_id", EquipmentIds.MAX_LENGTH);
		assertLength("task_bolt", "bolt_id", EquipmentIds.MAX_LENGTH);
		assertLength("task_bolt", "bit_id", TaskStepAttempt.BIT_ID_MAX_LENGTH);
		assertLength("task_bolt", "evidence_url", TaskBolt.EVIDENCE_URL_MAX_LENGTH);
		assertLength("task_bolt", "stop_reason", TaskBolt.STOP_REASON_MAX_LENGTH);
		assertLength("task_step_attempt", "detail", TaskStepAttempt.DETAIL_MAX_LENGTH);
		assertLength("task_step_attempt", "bit_id", TaskStepAttempt.BIT_ID_MAX_LENGTH);
		assertLength("task_order", "reject_reason", TaskOrder.REJECT_REASON_MAX_LENGTH);
		assertLength("task", "review_note", TaskReview.NOTE_MAX_LENGTH);
		assertLength("task", "inspection_note", InspectionResolution.NOTE_MAX_LENGTH);
		assertLength("task", "approval_note", TaskApproval.NOTE_MAX_LENGTH);
		assertLength("app_user", "gitlab_username", AppUser.USERNAME_MAX_LENGTH);
		assertLength("app_user", "display_name", AppUser.DISPLAY_NAME_MAX_LENGTH);
		assertLength("operator_action", "reject_reason", OperatorAction.REJECT_REASON_MAX_LENGTH);
		assertLength("operator_action", "order_id", 30);
		assertLength("robot_event", "robot_id", 30);
		assertLength("robot_event", "detail", RobotEventLog.DETAIL_MAX_LENGTH);
		assertLength("task_intervention", "note", Intervention.NOTE_MAX_LENGTH);
	}

	/** 결과 확인은 COMPLETED, 점검 처리는 ESCALATED 작업에만 남는다 (V5). 서비스를 거치지 않은 쓰기도 막는다 */
	@Test
	void reviewAndInspectionColumnsNeedMatchingStatus() {
		long id = taskService.create(TestEquipment.registerNew(jdbcTemplate), null).getId();
		try {
			assertThatThrownBy(() -> jdbcTemplate.update(
					"UPDATE task SET review_passed = true, reviewed_at = now() WHERE id = ?", id))
				.isInstanceOf(DataIntegrityViolationException.class).hasMessageContaining("task_review_check");
			assertThatThrownBy(() -> jdbcTemplate.update(
					"UPDATE task SET inspection_resolved_at = now() WHERE id = ?", id))
				.isInstanceOf(DataIntegrityViolationException.class)
				.hasMessageContaining("task_inspection_resolution_check");

			jdbcTemplate.update("UPDATE task SET status = 'COMPLETED', finished_at = now() WHERE id = ?", id);
			assertThatThrownBy(() -> jdbcTemplate.update("UPDATE task SET review_passed = true WHERE id = ?", id))
				.as("확인 시각 없이").isInstanceOf(DataIntegrityViolationException.class);
			assertThat(jdbcTemplate.update(
					"UPDATE task SET review_passed = true, reviewed_at = now() WHERE id = ?", id)).isEqualTo(1);
		}
		finally {
			jdbcTemplate.update("UPDATE task SET status = 'ABORTED', finished_at = now(), review_passed = NULL, "
					+ "reviewed_at = NULL WHERE id = ?", id);
		}
	}

	/**
	 * 운영자 승인 (V13). 서버 단계는 끝나지 않은 작업에만 있고, 승인·거절은 승인을 거치는 작업에 남기며
	 * 남기면 승인 단계가 끝난다. 서비스를 거치지 않은 쓰기도 막는다
	 */
	@Test
	void approvalColumnsFollowTheServerStage() {
		long admin = TestLogin.adminId(jdbcTemplate);
		long id = taskService.create(TestEquipment.registerNew(jdbcTemplate), null).getId();
		String decide = "UPDATE task SET approval_approved = true, approval_decided_at = now(), "
				+ "approval_decided_by = ?, server_stage = NULL, server_stage_started_at = NULL WHERE id = ?";
		try {
			assertThatThrownBy(() -> jdbcTemplate.update(
					"UPDATE task SET server_stage = 'APPROVAL', server_stage_started_at = now() WHERE id = ?", id))
				.as("시작 전(PENDING)").isInstanceOf(DataIntegrityViolationException.class)
				.hasMessageContaining("task_server_stage_status_check");
			jdbcTemplate.update("UPDATE task SET status = 'RUNNING', started_at = now() WHERE id = ?", id);
			assertThatThrownBy(() -> jdbcTemplate.update("UPDATE task SET server_stage = 'APPROVAL' WHERE id = ?", id))
				.as("시작 시각 없이").isInstanceOf(DataIntegrityViolationException.class)
				.hasMessageContaining("task_server_stage_started_check");
			assertThatThrownBy(() -> jdbcTemplate.update(decide, admin, id)).as("승인을 거치지 않는 작업")
				.isInstanceOf(DataIntegrityViolationException.class).hasMessageContaining("task_approval_check");

			jdbcTemplate.update("UPDATE task SET approval_required = true, server_stage = 'APPROVAL', "
					+ "server_stage_started_at = now() WHERE id = ?", id);
			assertThatThrownBy(() -> jdbcTemplate.update(
					"UPDATE task SET approval_approved = true, approval_decided_at = now() WHERE id = ?", id))
				.as("승인 단계를 끝내지 않고").isInstanceOf(DataIntegrityViolationException.class)
				.hasMessageContaining("task_approval_check");
			assertThatThrownBy(() -> jdbcTemplate.update("UPDATE task SET approval_note = '메모만' WHERE id = ?", id))
				.isInstanceOf(DataIntegrityViolationException.class).hasMessageContaining("task_approval_check");
			assertThat(jdbcTemplate.update(decide, admin, id)).isEqualTo(1);
		}
		finally {
			jdbcTemplate.update("UPDATE task SET status = 'ABORTED', finished_at = now(), server_stage = NULL, "
					+ "server_stage_started_at = NULL WHERE id = ?", id);
		}
	}

	/** 누가 했는지 (V12). 기록 없이 사람만 남지 않고, 서버가 보낸 pause 에는 사람이 없다 */
	@Test
	void whoDidItColumnsFollowTheirRecords() {
		long admin = TestLogin.adminId(jdbcTemplate);
		long id = taskService.create(TestEquipment.registerNew(jdbcTemplate), null).getId();
		try {
			assertThatThrownBy(() -> jdbcTemplate.update("UPDATE task SET reviewed_by = ? WHERE id = ?", admin, id))
				.as("확인 없이").isInstanceOf(DataIntegrityViolationException.class)
				.hasMessageContaining("task_reviewed_by_check");
			assertThatThrownBy(
					() -> jdbcTemplate.update("UPDATE task SET inspection_resolved_by = ? WHERE id = ?", admin, id))
				.as("처리 없이").isInstanceOf(DataIntegrityViolationException.class)
				.hasMessageContaining("task_inspection_resolved_by_check");
			String insert = """
					INSERT INTO operator_action (task_id, action, source, result, requested_at, user_id)
					VALUES (?, 'STOP', ?, 'NO_ACK', now(), ?)""";
			assertThatThrownBy(() -> jdbcTemplate.update(insert, id, "SERVER", admin))
				.isInstanceOf(DataIntegrityViolationException.class).hasMessageContaining("operator_action_user_check");
			assertThat(jdbcTemplate.update(insert, id, "OPERATOR", admin)).isEqualTo(1);
			assertThat(jdbcTemplate.update(insert, id, "SERVER", null)).isEqualTo(1);
		}
		finally {
			jdbcTemplate.update("DELETE FROM operator_action WHERE task_id = ?", id);
			jdbcTemplate.update("UPDATE task SET status = 'ABORTED', finished_at = now() WHERE id = ?", id);
		}
	}

	private void assertLength(String table, String column, int expected) {
		Integer length = jdbcTemplate.queryForObject("""
				SELECT character_maximum_length
				FROM information_schema.columns
				WHERE table_schema = current_schema() AND table_name = ? AND column_name = ?
				""", Integer.class, table, column);

		assertThat(length).as(table + "." + column).isEqualTo(expected);
	}

	private void assertCheckMatches(String table, String column, Class<? extends Enum<?>> type) {
		List<String> definitions = jdbcTemplate.queryForList("""
				SELECT pg_get_constraintdef(c.oid)
				FROM pg_constraint c
				JOIN pg_class t ON t.oid = c.conrelid
				JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = ANY (c.conkey)
				WHERE c.contype = 'c' AND t.relname = ? AND a.attname = ? AND cardinality(c.conkey) = 1
				""", String.class, table, column);

		assertThat(definitions).as(table + "." + column + " CHECK").hasSize(1);
		Set<String> expected = Arrays.stream(type.getEnumConstants()).map(Enum::name).collect(Collectors.toSet());
		assertThat(quoted(definitions.getFirst())).as(table + "." + column).isEqualTo(expected);
	}

	private String indexDefinition(String name) {
		return jdbcTemplate.queryForObject("SELECT indexdef FROM pg_indexes WHERE indexname = ?", String.class, name);
	}

	private static Set<String> quoted(String definition) {
		return QUOTED.matcher(definition).results().map(match -> match.group(1)).collect(Collectors.toSet());
	}

	private static Set<String> names(Collection<TaskStatus> statuses) {
		return statuses.stream().map(Enum::name).collect(Collectors.toSet());
	}

}

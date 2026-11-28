package com.a201.backend.robot;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

import java.nio.charset.StandardCharsets;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.SQLException;
import java.time.Duration;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;

import javax.sql.DataSource;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;

import com.a201.backend.robot.FakeRobot.Received;
import com.a201.backend.robot.RobotInbox.NextOrder;
import com.a201.backend.task.FailureCode;
import com.a201.backend.task.InspectionVerdict;
import com.a201.backend.task.OrderStatus;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskStatus;

import tools.jackson.databind.JsonNode;

/** 로봇 이벤트를 작업에 반영하기 (통신 규격 4.3, 6.2). 테스트 케이스 5~10. */
class RobotEventHandlingTests extends RobotMqttTestBase {

	private static final Duration NOTHING_WITHIN = Duration.ofMillis(500);

	@Autowired
	RobotInbox inbox;

	@Autowired
	DataSource dataSource;

	@Test
	void sameEventIdIsAppliedOnce() {
		Task task = startTask(EQUIPMENT);
		String order = inspectionOrder(task);
		String eventId = UUID.randomUUID().toString();

		robot.event(eventId, "STEP_STARTED", order, "stepSeq", 1, "action", "NAVIGATE", "startedAt", nowMillis());
		robot.event(eventId, "STEP_STARTED", order, "stepSeq", 1, "action", "NAVIGATE", "startedAt", nowMillis());
		// 받은 순서대로 처리하므로 이것을 받았으면 앞의 두 개도 처리했다
		sendEvent("STEP_FINISHED", order, "stepSeq", 1, "action", "NAVIGATE", "result", "SUCCEEDED", "retries", 0,
				"startedAt", nowMillis(), "finishedAt", nowMillis());

		assertThat(receivedEvents()).as("두 번째 STEP_STARTED 는 남기지 않는다").isEqualTo(2);
		assertThat(task(task.getId()).getSteps().get(0).getAttempts()).hasSize(1);
	}

	@Test
	void orderFinishedWaitsForRemainingEventsThenSendsMaintenanceOrder() throws Exception {
		Task task = startTask(EQUIPMENT);
		String order = inspectionOrder(task);
		sendState("AUTO", order, "RUNNING");
		inspected(order, "eq-lin-01-b01", "MISALIGNED", "LOOSE_SUSPECTED");
		inspected(order, "eq-lin-01-b02", "ALIGNED", "OK");

		sendEvent("ORDER_FINISHED", order, "result", "COMPLETED", "eventCount", 3);

		assertThat(heldFinishes()).isEqualTo(1);
		assertThat(task(task.getId()).getInspectionVerdict()).as("아직 판정하지 않는다").isNull();
		assertThat(robot.nextOrder(NOTHING_WITHIN)).isNull();

		inspected(order, "eq-lin-01-b03", "ALIGNED", "OK");

		Received sent = robot.nextOrder(WAIT);
		assertThat(sent).as("세 번째 이벤트를 받으면 판정하고 정비 지시를 보낸다").isNotNull();
		JsonNode maintenance = sent.json();
		assertThat(maintenance.get("orderId").asString()).isEqualTo("ord-" + task.getId() + "-2");
		assertThat(maintenance.get("orderType").asString()).isEqualTo("MAINTENANCE");
		assertThat(maintenance.get("bitId").asString()).isEqualTo("HEX3");
		assertThat(maintenance.get("steps").get(0).get("action").asString()).isEqualTo("CHANGE_BIT");
		assertThat(task(task.getId()).getInspectionVerdict()).isEqualTo(InspectionVerdict.LOOSE);
		assertThat(heldFinishes()).isZero();
	}

	@Test
	void orderFinishedIsJudgedWithReceivedEventsAfterTenSeconds() throws Exception {
		Task task = startTask(EQUIPMENT);
		String order = inspectionOrder(task);
		sendState("AUTO", order, "RUNNING");
		inspected(order, "eq-lin-01-b01", "ALIGNED", "OK");
		inspected(order, "eq-lin-01-b02", "ALIGNED", "OK");
		sendEvent("ORDER_FINISHED", order, "result", "COMPLETED", "eventCount", 3);

		clock.advance(Duration.ofMillis(9900));
		ticker.tick();

		assertThat(heldFinishes()).isEqualTo(1);
		assertThat(task(task.getId()).getInspectionVerdict()).isNull();
		assertThat(robot.nextOrder(NOTHING_WITHIN)).isNull();

		clock.advance(Duration.ofMillis(100));
		ticker.tick();

		assertThat(heldFinishes()).isZero();
		assertThat(task(task.getId()).getInspectionVerdict()).as("b03 결과가 없어 판정 불가")
			.isEqualTo(InspectionVerdict.UNDETERMINED);
		JsonNode returning = robot.nextOrder(WAIT).json();
		assertThat(returning.get("orderType").asString()).isEqualTo("RETURN");
		assertThat(returning.get("steps")).extracting(step -> step.get("action").asString())
			.containsExactly("UNDOCK", "NAVIGATE");
	}

	@Test
	void heldFinishWaitsTenSecondsAfterReconnect() throws Exception {
		Task task = startTask(EQUIPMENT);
		String order = inspectionOrder(task);
		sendState("AUTO", order, "RUNNING");
		inspected(order, "eq-lin-01-b01", "ALIGNED", "OK");
		inspected(order, "eq-lin-01-b02", "ALIGNED", "OK");
		sendEvent("ORDER_FINISHED", order, "result", "COMPLETED", "eventCount", 3);
		clock.advance(Duration.ofSeconds(5));
		broker.connected(clock.instant());

		clock.advance(Duration.ofSeconds(5));
		ticker.tick();

		assertThat(heldFinishes()).as("받은 지 10초지만 다시 붙은 지 5초. 남은 이벤트가 세션에서 올 수 있다").isEqualTo(1);
		assertThat(task(task.getId()).getInspectionVerdict()).isNull();

		clock.advance(Duration.ofSeconds(5));
		ticker.tick();

		assertThat(heldFinishes()).isZero();
		assertThat(task(task.getId()).getInspectionVerdict()).isEqualTo(InspectionVerdict.UNDETERMINED);
	}

	@Test
	void failedOrderHaltsTaskWithoutNextOrder() throws Exception {
		Task task = startTask(EQUIPMENT);
		String order = inspectionOrder(task);
		sendState("AUTO", order, "RUNNING");

		sendEvent("ORDER_FINISHED", order, "result", "FAILED", "failedStepSeq", 1, "failureCode",
				"BIT_CHANGE_FAILED", "eventCount", 0);

		Task halted = task(task.getId());
		assertThat(halted.getStatus()).isEqualTo(TaskStatus.HALTED);
		assertThat(halted.getHaltReason()).isEqualTo(FailureCode.BIT_CHANGE_FAILED);
		assertThat(robot.nextOrder(NOTHING_WITHIN)).isNull();
	}

	@Test
	void ignoresOtherRobotMismatchedRobotIdServerTopicAndBrokenJson() {
		Task task = startTask(EQUIPMENT);
		String order = inspectionOrder(task);

		robot.raw("mm/v1/mm-02/event", stepStarted("mm-02", order));
		robot.raw("mm/v1/mm-01/event", stepStarted("mm-02", order));
		robot.raw(RobotTopics.SERVER_CONNECTION, """
				{ "schemaVersion": "1.0", "ts": 1792022400000, "connectionState": "OFFLINE" }""");
		robot.raw("mm/v1/mm-01/event", "{ \"eventId\": ");
		// 앞의 것들을 버린 뒤에도 연결이 살아 있고 다음 이벤트를 처리한다
		sendEvent("STEP_STARTED", order, "stepSeq", 1, "action", "NAVIGATE", "startedAt", nowMillis());

		assertThat(receivedEvents()).isEqualTo(1);
		assertThat(task(task.getId()).getSteps().get(0).getAttempts()).hasSize(1);
	}

	/** 남은 이벤트를 기다리는 ORDER_FINISHED 도 지시를 받은 것으로 본다. 수락 state 가 늦어도 응답 없음으로 멈추지 않는다 */
	@Test
	void heldFinishCountsAsAcceptance() throws Exception {
		Task task = startTask(EQUIPMENT);
		String order = inspectionOrder(task);
		sendEvent("ORDER_FINISHED", order, "result", "COMPLETED", "eventCount", 3);

		clock.advance(OrderResponseCheck.RESPONSE_TIMEOUT.plusSeconds(1));
		ticker.tick();

		Task waiting = task(task.getId());
		assertThat(waiting.getStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(waiting.getOrders().get(0).getStatus()).isEqualTo(OrderStatus.ACCEPTED);

		inspected(order, "eq-lin-01-b01", "ALIGNED", "OK");
		inspected(order, "eq-lin-01-b02", "ALIGNED", "OK");
		inspected(order, "eq-lin-01-b03", "ALIGNED", "OK");

		assertThat(robot.nextOrder(WAIT).json().get("orderType").asString()).isEqualTo("RETURN");
		assertThat(task(task.getId()).getInspectionVerdict()).isEqualTo(InspectionVerdict.NO_ISSUE);
	}

	/**
	 * 1초 확인이 기다리던 ORDER_FINISHED 를 넘기는 중에 남은 이벤트가 와도 교착하지 않는다.
	 * 작업 행을 따로 잠가 두고, 이벤트 처리가 먼저 기다리고 1초 확인이 그 뒤에 기다리게 순서를 고정한다.
	 */
	@Test
	void lastEventDuringExpiredReleaseDoesNotDeadlock() throws Exception {
		Task task = startTask(EQUIPMENT);
		String order = inspectionOrder(task);
		sendState("AUTO", order, "RUNNING");
		inspected(order, "eq-lin-01-b01", "ALIGNED", "OK");
		inspected(order, "eq-lin-01-b02", "ALIGNED", "OK");
		sendEvent("ORDER_FINISHED", order, "result", "COMPLETED", "eventCount", 3);
		clock.advance(RobotInbox.FINISH_WAIT);

		String last = UUID.randomUUID().toString();
		CompletableFuture<List<NextOrder>> expired;
		try (Connection blocker = dataSource.getConnection()) {
			blocker.setAutoCommit(false);
			lockTask(blocker, task.getId());
			robot.event(last, "INSPECTION_RESULT", order, "equipmentId", EQUIPMENT, "boltId", "eq-lin-01-b03",
					"torqueMark", "ALIGNED", "robotVerdict", "OK", "evidence", List.of());
			awaitLockWaiters(1);
			expired = CompletableFuture.supplyAsync(() -> inbox.releaseExpired(clock.instant()));
			awaitLockWaiters(2);
			blocker.commit();
		}

		assertThat(expired.get(WAIT.toSeconds(), TimeUnit.SECONDS)).as("남은 이벤트를 받은 쪽이 넘긴다").isEmpty();
		awaitReceived(last);
		assertThat(heldFinishes()).isZero();
		assertThat(task(task.getId()).getInspectionVerdict()).isEqualTo(InspectionVerdict.NO_ISSUE);
		assertThat(robot.nextOrder(WAIT).json().get("orderType").asString()).isEqualTo("RETURN");
		assertThat(robot.nextOrder(NOTHING_WITHIN)).as("한 번만 보낸다").isNull();
	}

	private static void lockTask(Connection connection, long taskId) throws SQLException {
		try (PreparedStatement lock = connection.prepareStatement("SELECT id FROM task WHERE id = ? FOR UPDATE")) {
			lock.setLong(1, taskId);
			lock.executeQuery().close();
		}
	}

	/** 행 잠금을 기다리는 DB 세션이 count 개가 될 때까지 기다린다 */
	private void awaitLockWaiters(int count) {
		await().atMost(WAIT)
			.until(() -> jdbc.queryForObject("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock'",
					Integer.class) == count);
	}

	private void inspected(String order, String boltId, String torqueMark, String verdict) {
		sendEvent("INSPECTION_RESULT", order, "equipmentId", EQUIPMENT, "boltId", boltId, "torqueMark", torqueMark,
				"robotVerdict", verdict, "evidence", List.of());
	}

	private static String inspectionOrder(Task task) {
		return "ord-" + task.getId() + "-1";
	}

	private String stepStarted(String robotId, String order) {
		return new String(RobotMessages.write(FakeRobot.fields("schemaVersion", "1.0", "ts", nowMillis(), "robotId",
				robotId, "eventId", UUID.randomUUID().toString(), "type", "STEP_STARTED", "orderId", order,
				"stepSeq", 1, "action", "NAVIGATE", "startedAt", nowMillis())), StandardCharsets.UTF_8);
	}

}

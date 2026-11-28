package com.a201.backend.robot;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Duration;
import java.util.List;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import com.a201.backend.TestEquipment;
import com.a201.backend.robot.FakeRobot.Received;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskStatus;

import tools.jackson.databind.JsonNode;

/**
 * 대기 작업 시작: 로봇이 연결돼 있고 mode 가 IDLE 이며 맡은 작업이 없으면 가장 오래된 PENDING 부터 (task-state.md 10장).
 * 테스트 케이스 17~20.
 */
class PendingTaskStartTests extends RobotMqttTestBase {

	private static final Duration NOTHING_WITHIN = Duration.ofMillis(500);

	private static final String OTHER_EQUIPMENT = "eq-lin-02";

	@BeforeEach
	void registerOtherEquipment() {
		TestEquipment.register(jdbc, OTHER_EQUIPMENT);
	}

	@Test
	void startsOldestPendingTaskWhenRobotIsOnlineAndIdle() throws Exception {
		Task first = taskService.create(EQUIPMENT, null);
		Task second = taskService.create(OTHER_EQUIPMENT, null);
		sendConnection("ONLINE");
		sendState("IDLE", null, null);

		ticker.tick();

		Received sent = robot.nextOrder(WAIT);
		assertThat(sent).isNotNull();
		assertThat(sent.message().getQos()).isEqualTo(1);
		assertThat(sent.message().isRetained()).isFalse();
		assertThat(sent.message().getProperties().getMessageExpiryInterval()).isBetween(1L, 3L);
		JsonNode order = sent.json();
		assertThat(order.get("orderId").asString()).isEqualTo("ord-" + first.getId() + "-1");
		assertThat(order.get("workOrderId").asString()).isEqualTo("wo-" + first.getId());
		assertThat(order.get("orderType").asString()).isEqualTo("INSPECTION");
		assertThat(order.get("equipmentId").asString()).isEqualTo(EQUIPMENT);
		JsonNode steps = order.get("steps");
		assertThat(steps).extracting(step -> step.get("action").asString())
			.containsExactly("NAVIGATE", "DOCK", "CHECK_BOLT");
		assertThat(steps.get(0).get("params").get("target").asString()).isEqualTo("eq-lin-01.dock");
		assertThat(steps.get(2).get("params").get("boltIds")).extracting(JsonNode::asString)
			.containsExactly("eq-lin-01-b01", "eq-lin-01-b02", "eq-lin-01-b03");
		assertThat(task(first.getId()).getStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(task(second.getId()).getStatus()).isEqualTo(TaskStatus.PENDING);

		ticker.tick();

		assertThat(robot.nextOrder(NOTHING_WITHIN)).as("맡은 작업이 있으면 시작하지 않는다").isNull();
		assertThat(task(second.getId()).getStatus()).isEqualTo(TaskStatus.PENDING);
	}

	@Test
	void waitsFiveSecondsAfterReconnectBeforeStarting() throws Exception {
		Task task = taskService.create(EQUIPMENT, null);
		sendConnection("ONLINE");
		sendState("IDLE", null, null);
		broker.connected(clock.instant());

		clock.advance(Duration.ofSeconds(4));
		ticker.tick();

		assertThat(task(task.getId()).getStatus()).as("다시 붙은 지 4초. 쌓인 connection 을 아직 못 받았을 수 있다")
			.isEqualTo(TaskStatus.PENDING);

		clock.advance(Duration.ofSeconds(1));
		ticker.tick();

		assertThat(task(task.getId()).getStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(robot.nextOrder(WAIT)).isNotNull();
	}

	/** 다시 연결된 로봇의 그 전 state 로 시작하지 않는다. 재시작해 아직 부팅 중일 수 있다 */
	@Test
	void waitsForNewStateAfterRobotReconnects() throws Exception {
		Task task = taskService.create(EQUIPMENT, null);
		sendConnection("ONLINE");
		sendState("IDLE", null, null);
		sendConnection("CONNECTIONBROKEN");
		sendConnection("ONLINE");

		ticker.tick();

		assertThat(task(task.getId()).getStatus()).as("끊기기 전 IDLE 만 안다").isEqualTo(TaskStatus.PENDING);
		assertThat(robot.nextOrder(NOTHING_WITHIN)).isNull();

		sendState("IDLE", null, null);
		ticker.tick();

		assertThat(task(task.getId()).getStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(robot.nextOrder(WAIT)).isNotNull();
	}

	@Test
	void doesNotStartWhenRobotIsNotOnline() throws Exception {
		Task task = taskService.create(EQUIPMENT, null);

		sendState("IDLE", null, null);
		ticker.tick();
		assertThat(task(task.getId()).getStatus()).as("연결 기록 없음").isEqualTo(TaskStatus.PENDING);

		for (String connection : List.of("OFFLINE", "CONNECTIONBROKEN")) {
			sendConnection(connection);
			ticker.tick();
			assertThat(task(task.getId()).getStatus()).as(connection).isEqualTo(TaskStatus.PENDING);
		}
		assertThat(robot.nextOrder(NOTHING_WITHIN)).isNull();
	}

	@Test
	void doesNotStartUnlessRobotIsIdle() throws Exception {
		Task task = taskService.create(EQUIPMENT, null);
		sendConnection("ONLINE");

		ticker.tick();
		assertThat(task(task.getId()).getStatus()).as("state 없음").isEqualTo(TaskStatus.PENDING);

		for (String mode : List.of("AUTO", "PAUSED", "FAULT")) {
			sendState(mode, null, null);
			ticker.tick();
			assertThat(task(task.getId()).getStatus()).as(mode).isEqualTo(TaskStatus.PENDING);
		}
		assertThat(robot.nextOrder(NOTHING_WITHIN)).isNull();
	}

	@Test
	void startsNextPendingTaskAfterFinishedTaskWhenRobotIsIdleAgain() throws Exception {
		Task first = taskService.create(EQUIPMENT, null);
		Task second = taskService.create(OTHER_EQUIPMENT, null);
		sendConnection("ONLINE");
		sendState("IDLE", null, null);
		ticker.tick();
		String inspection = robot.nextOrder(WAIT).json().get("orderId").asString();

		sendState("AUTO", inspection, "RUNNING");
		for (String bolt : List.of("eq-lin-01-b01", "eq-lin-01-b02", "eq-lin-01-b03")) {
			sendEvent("INSPECTION_RESULT", inspection, "equipmentId", EQUIPMENT, "boltId", bolt, "torqueMark",
					"ALIGNED", "robotVerdict", "OK", "evidence", List.of());
		}
		sendEvent("ORDER_FINISHED", inspection, "result", "COMPLETED", "eventCount", 3);
		JsonNode returning = robot.nextOrder(WAIT).json();
		assertThat(returning.get("orderType").asString()).isEqualTo("RETURN");
		String returnOrder = returning.get("orderId").asString();
		sendState("AUTO", returnOrder, "RUNNING");
		sendEvent("ORDER_FINISHED", returnOrder, "result", "COMPLETED", "eventCount", 0);
		assertThat(task(first.getId()).getStatus()).as("오경보").isEqualTo(TaskStatus.DISMISSED);

		sendState("IDLE", returnOrder, "COMPLETED");
		ticker.tick();

		JsonNode next = robot.nextOrder(WAIT).json();
		assertThat(next.get("orderId").asString()).isEqualTo("ord-" + second.getId() + "-1");
		assertThat(next.get("equipmentId").asString()).isEqualTo(OTHER_EQUIPMENT);
		assertThat(task(second.getId()).getStatus()).isEqualTo(TaskStatus.RUNNING);
	}

}

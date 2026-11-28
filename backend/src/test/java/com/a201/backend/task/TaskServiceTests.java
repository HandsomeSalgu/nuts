package com.a201.backend.task;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.tuple;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Import;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

import com.a201.backend.TestEquipment;
import com.a201.backend.TestcontainersConfiguration;

import jakarta.persistence.EntityManager;

/**
 * 작업 서비스와 스키마(V2, V3)를 실제 PostgreSQL 로 확인한다. 기본은 테스트마다 롤백한다.
 * 트랜잭션 동작을 보는 테스트는 테스트 트랜잭션 없이 직접 트랜잭션을 연다.
 */
@Import(TestcontainersConfiguration.class)
@SpringBootTest
@Transactional
class TaskServiceTests {

	@Autowired
	TaskService taskService;

	@Autowired
	EntityManager entityManager;

	@Autowired
	JdbcTemplate jdbcTemplate;

	@Autowired
	PlatformTransactionManager transactionManager;

	@Autowired
	BoltRegistry boltRegistry;

	private static final Instant HALTED_AT = Instant.parse("2026-10-21T01:00:00Z");

	/** 테스트 설정(config/application.yml)의 체결 볼트 표에 있는 설비 */
	private static final String EQUIPMENT_WITH_BOLTS = "eq-lin-01";

	@Test
	void flywayAppliesTaskTablesMigrations() {
		Integer applied = jdbcTemplate.queryForObject(
				"SELECT count(*) FROM flyway_schema_history WHERE version IN ('2', '3') AND success", Integer.class);

		assertThat(applied).isEqualTo(2);
	}

	@Test
	void boltTableIsReadFromConfigurationInOrder() {
		assertThat(boltRegistry.boltsOf(EQUIPMENT_WITH_BOLTS)).containsExactly(
				new BoltRegistry.Bolt("eq-lin-01-b01", "HEX3"),
				new BoltRegistry.Bolt("eq-lin-01-b02", "SKT7"),
				new BoltRegistry.Bolt("eq-lin-01-b03", "PH2"));
		assertThat(boltRegistry.boltsOf("eq-none")).isEmpty();
	}

	@Test
	void orderReportsArePersistedAndReloaded() {
		long event = TestEquipment.anomalyEvent(jdbcTemplate, EQUIPMENT_WITH_BOLTS);
		long id = taskService.create(EQUIPMENT_WITH_BOLTS, event).getId();

		RobotOrder inspection = taskService.start(id);
		taskService.acceptOrder(inspection.orderId());
		inspection.steps().forEach(step -> {
			taskService.recordStepStarted(inspection.orderId(), step.seq(), step.action(),
					Instant.parse("2026-10-29T01:00:00Z"));
			taskService.recordStepFinished(inspection.orderId(), TaskTest.succeeded(step.seq(), step.action()));
		});
		taskService.recordInspection(inspection.orderId(),
				TaskTest.inspected("eq-lin-01-b01", RobotVerdict.LOOSE_SUSPECTED));
		taskService.recordInspection(inspection.orderId(), TaskTest.inspected("eq-lin-01-b02", RobotVerdict.OK));
		taskService.recordInspection(inspection.orderId(), TaskTest.inspected("eq-lin-01-b03", RobotVerdict.OK));
		EventHandling handling = taskService.finishOrder(inspection.orderId(), TaskTest.completed());
		entityManager.flush();
		entityManager.clear();

		assertThat(inspection.orderId()).isEqualTo("ord-" + id + "-1");
		assertThat(inspection.workOrderId()).isEqualTo("wo-" + id);
		assertThat(handling.nextOrder()).get().satisfies(next -> {
			assertThat(next.orderType()).isEqualTo(OrderType.MAINTENANCE);
			assertThat(next.bitId()).isEqualTo("HEX3");
		});

		Task reloaded = taskService.get(id);
		assertThat(reloaded.getStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(reloaded.getAnomalyEventId()).isEqualTo(event);
		assertThat(reloaded.getInspectionVerdict()).isEqualTo(InspectionVerdict.LOOSE);
		assertThat(reloaded.getSteps()).hasSize(10);
		assertThat(reloaded.getSteps().get(2).getParams()).as("JSONB params").isEqualTo(Map.of(
				"boltIds", List.of("eq-lin-01-b01", "eq-lin-01-b02", "eq-lin-01-b03"), "method", "TORQUE_MARK"));
		assertThat(reloaded.getOrders()).extracting(TaskOrder::getOrderId, TaskOrder::getStatus).containsExactly(
				tuple("ord-" + id + "-1", OrderStatus.COMPLETED),
				tuple("ord-" + id + "-2", OrderStatus.SENT));
		assertThat(reloaded.getOrders().getFirst().getAcceptedAt()).isNotNull();
		assertThat(reloaded.getBolts()).extracting(TaskBolt::getBoltId, TaskBolt::getRobotVerdict).containsExactly(
				tuple("eq-lin-01-b01", RobotVerdict.LOOSE_SUSPECTED),
				tuple("eq-lin-01-b02", RobotVerdict.OK),
				tuple("eq-lin-01-b03", RobotVerdict.OK));
		TaskStepAttempt navigate = reloaded.getSteps().getFirst().getAttempts().getFirst();
		assertThat(navigate.getOrderId()).isEqualTo(inspection.orderId());
		assertThat(navigate.getOutcome()).isEqualTo(StepOutcome.SUCCEEDED);
		assertThat(navigate.getStartedAt()).isEqualTo(Instant.parse("2026-10-29T01:00:00Z"));
		assertThat(navigate.getReceivedAt()).as("서버 수신 시각").isNotNull();
		assertThat(taskService.statusChanges(id)).extracting(TaskStatusChange::getToStatus)
				.containsExactly(TaskStatus.PENDING, TaskStatus.RUNNING);
	}

	@Test
	void idsAtMaxLengthAreSaved() {
		String equipmentId = TestEquipment.register(jdbcTemplate,
				("eq-" + suffix() + "-").concat("e".repeat(EquipmentIds.MAX_LENGTH)).substring(0, EquipmentIds.MAX_LENGTH));
		String boltId = "b".repeat(EquipmentIds.MAX_LENGTH);
		long id = taskService.create(equipmentId, null).getId();
		RobotOrder inspection = taskService.start(id);
		taskService.acceptOrder(inspection.orderId());

		taskService.recordInspection(inspection.orderId(), TaskTest.inspected(boltId, RobotVerdict.OK));
		entityManager.flush();
		entityManager.clear();

		Task reloaded = taskService.get(id);
		assertThat(reloaded.getEquipmentId()).isEqualTo(equipmentId);
		assertThat(reloaded.getBolts()).as("표에 없는 볼트도 그대로 남는다")
				.extracting(TaskBolt::getBoltId, TaskBolt::isRegistered).containsExactly(tuple(boltId, false));
	}

	@Test
	void unknownOrderIsIgnored() {
		assertThat(taskService.acceptOrder("ord-0-1").kind()).isEqualTo(EventHandling.Kind.IGNORED);
	}

	@Test
	void haltReasonIsPersistedOnAttemptAndStatusChange() {
		Task created = taskService.create(equipment(), null);
		RobotOrder order = taskService.start(created.getId());
		taskService.recordStepStarted(order.orderId(), 1, StepType.NAVIGATE, HALTED_AT);

		entityManager.find(Task.class, created.getId()).halt(FailureCode.STOP_REQUESTED, HALTED_AT);
		entityManager.flush();
		entityManager.clear();

		Task reloaded = taskService.get(created.getId());
		assertThat(reloaded.getHaltReason()).isEqualTo(FailureCode.STOP_REQUESTED);
		TaskStepAttempt attempt = reloaded.getSteps().getFirst().getAttempts().getFirst();
		assertThat(attempt.getHaltReason()).isEqualTo(FailureCode.STOP_REQUESTED);
		assertThat(attempt.getHaltedAt()).isEqualTo(HALTED_AT);
		assertThat(taskService.statusChanges(created.getId())).last().satisfies(change -> {
			assertThat(change.getToStatus()).isEqualTo(TaskStatus.HALTED);
			assertThat(change.getReason()).isEqualTo(FailureCode.STOP_REQUESTED);
			assertThat(change.getChangedAt()).isEqualTo(HALTED_AT);
		});
	}

	@Test
	void equipmentIdIsNormalizedBeforeDuplicateCheck() {
		String equipment = equipment();

		Task created = taskService.create("  " + equipment.toUpperCase() + " ", null);

		assertThat(created.getEquipmentId()).isEqualTo(equipment);
		assertThatThrownBy(() -> taskService.create(equipment, null)).isInstanceOf(TaskConflictException.class);
	}

	@Test
	void malformedEquipmentIdIsRejected() {
		assertThatThrownBy(() -> taskService.create("eq/01", null)).isInstanceOf(InvalidEquipmentIdException.class);
	}

	@Test
	void secondTaskForSameEquipmentIsRejected() {
		String equipment = equipment();
		taskService.create(equipment, null);

		assertThatThrownBy(() -> taskService.create(equipment, null))
				.isInstanceOfSatisfying(TaskConflictException.class,
						e -> assertThat(e.reason()).isEqualTo(TaskConflictException.Reason.EQUIPMENT_BUSY));
	}

	@Test
	void robotTakesOneTaskAtATime() {
		Task first = taskService.create(equipment(), null);
		Task second = taskService.create(equipment(), null);
		taskService.start(first.getId());

		assertThatThrownBy(() -> taskService.start(second.getId()))
				.isInstanceOfSatisfying(TaskConflictException.class,
						e -> assertThat(e.reason()).isEqualTo(TaskConflictException.Reason.ROBOT_BUSY));
	}

	@Test
	void robotIsBusyOnlyWhileTaskIsRunningOrHalted() {
		Task created = taskService.create(equipment(), null);
		assertThat(taskService.findInProgress("mm-01")).as("시작 전(PENDING)은 작업 중이 아니다").isEmpty();

		taskService.start(created.getId());
		assertThat(taskService.findInProgress("mm-01")).get()
				.extracting(Task::getId, Task::getStatus).containsExactly(created.getId(), TaskStatus.RUNNING);

		entityManager.find(Task.class, created.getId()).halt(FailureCode.STOP_REQUESTED, HALTED_AT);
		entityManager.flush();
		assertThat(taskService.findInProgress("mm-01")).as("멈춘 작업도 로봇이 맡고 있다").get()
				.extracting(Task::getStatus).isEqualTo(TaskStatus.HALTED);

		entityManager.find(Task.class, created.getId()).abort(Instant.parse("2026-10-21T01:00:00Z"));
		entityManager.flush();
		assertThat(taskService.findInProgress("mm-01")).as("끝난 작업은 작업 중이 아니다").isEmpty();
	}

	@Test
	void unknownRobotIsReported() {
		assertThatThrownBy(() -> taskService.findInProgress("mm-99")).isInstanceOf(RobotNotFoundException.class);
	}

	@Test
	void missingTaskIsReported() {
		assertThatThrownBy(() -> taskService.get(-1)).isInstanceOf(TaskNotFoundException.class);
	}

	@Test
	@Transactional(propagation = Propagation.NOT_SUPPORTED)
	void conflictFoundBeforehandKeepsCallerTransaction() {
		String equipment = equipment();

		Boolean callerRollbackOnly = transactions().execute(status -> {
			taskService.create(equipment, null);
			assertThatThrownBy(() -> taskService.create(equipment, null)).isInstanceOf(TaskConflictException.class);
			boolean rollbackOnly = status.isRollbackOnly();
			status.setRollbackOnly(); // 테스트 데이터를 남기지 않는다
			return rollbackOnly;
		});

		assertThat(callerRollbackOnly).as("미리 확인한 충돌은 부른 쪽 트랜잭션을 깨지 않는다").isFalse();
	}

	@Test
	@Transactional(propagation = Propagation.NOT_SUPPORTED)
	void duplicateAnomalyEventIsRejectedByDatabase() {
		long event = TestEquipment.anomalyEvent(jdbcTemplate, equipment());

		Boolean callerRollbackOnly = transactions().execute(status -> {
			taskService.create(equipment(), event);
			assertThatThrownBy(() -> taskService.create(equipment(), event))
					.isInstanceOfSatisfying(TaskConflictException.class,
							e -> assertThat(e.reason()).isEqualTo(TaskConflictException.Reason.ANOMALY_EVENT_USED))
					.hasMessageContaining("이상 이벤트 " + event);
			boolean rollbackOnly = status.isRollbackOnly();
			status.setRollbackOnly();
			return rollbackOnly;
		});

		assertThat(callerRollbackOnly).as("DB 가 막은 충돌은 부른 쪽 트랜잭션도 롤백한다").isTrue();
	}

	@Test
	@Transactional(propagation = Propagation.NOT_SUPPORTED)
	void robotConflictCaughtOnlyByDatabaseIsReportedAsConflict() throws Exception {
		// 다른 테스트의 로봇(mm-01)에 커밋된 행을 남기지 않도록 이 테스트만의 로봇으로 만든다
		String robot = "robot-" + suffix();
		long taskId = insertTaskReturningId(robot, equipment(), "PENDING");
		jdbcTemplate.update("INSERT INTO task_step (task_id, seq, step, order_type, params, status) VALUES "
				+ "(?, 1, 'NAVIGATE', 'INSPECTION', '{}', 'PENDING'), (?, 2, 'DOCK', 'INSPECTION', '{}', 'PENDING'), "
				+ "(?, 3, 'CHECK_BOLT', 'INSPECTION', '{}', 'PENDING')", taskId, taskId, taskId);
		CountDownLatch otherInserted = new CountDownLatch(1);
		CountDownLatch releaseOther = new CountDownLatch(1);
		ExecutorService executor = Executors.newFixedThreadPool(2);
		try {
			// 다른 트랜잭션이 같은 로봇의 RUNNING 작업을 넣고 커밋하지 않은 채 기다린다
			Future<?> other = executor.submit(() -> transactions().executeWithoutResult(status -> {
				insertTask(robot, equipment(), "RUNNING");
				otherInserted.countDown();
				await(releaseOther);
			}));
			assertThat(otherInserted.await(10, TimeUnit.SECONDS)).isTrue();
			// 사전 확인은 커밋 전 행을 보지 못해 통과하고, flush 가 unique index 에서 기다리는 동안 다른 쪽이 커밋한다
			executor.submit(() -> {
				sleep(500);
				releaseOther.countDown();
			});

			Boolean callerRollbackOnly = transactions().execute(status -> {
				assertThatThrownBy(() -> taskService.start(taskId))
						.isInstanceOfSatisfying(TaskConflictException.class,
								e -> assertThat(e.reason()).isEqualTo(TaskConflictException.Reason.ROBOT_BUSY));
				boolean rollbackOnly = status.isRollbackOnly();
				status.setRollbackOnly();
				return rollbackOnly;
			});

			other.get(10, TimeUnit.SECONDS);
			assertThat(callerRollbackOnly).as("DB unique index 경로로 막혔다").isTrue();
		}
		finally {
			executor.shutdownNow();
		}
	}

	@Test
	void databaseBlocksSecondUnfinishedTaskForEquipment() {
		String equipment = equipment();
		insertTask("mm-01", equipment, "COMPLETED");
		insertTask("mm-01", equipment, "PENDING");

		assertThatThrownBy(() -> insertTask("mm-01", equipment, "HALTED"))
				.isInstanceOf(DataIntegrityViolationException.class);
	}

	@Test
	void databaseBlocksSecondInProgressTaskForRobot() {
		String robot = "robot-" + suffix();
		insertTask(robot, equipment(), "PENDING");
		insertTask(robot, equipment(), "RUNNING");

		assertThatThrownBy(() -> insertTask(robot, equipment(), "HALTED"))
				.isInstanceOf(DataIntegrityViolationException.class);
	}

	@Test
	void databaseRejectsUnknownEnumValue() {
		assertThatThrownBy(() -> jdbcTemplate.update(
				"INSERT INTO task (robot_id, equipment_id, status, inspection_verdict, created_at) "
						+ "VALUES (?, ?, ?, ?, now())",
				"mm-01", equipment(), "PENDING", "BOLT_LOOSE"))
				.isInstanceOf(DataIntegrityViolationException.class);
	}

	private TransactionTemplate transactions() {
		return new TransactionTemplate(transactionManager);
	}

	private void insertTask(String robotId, String equipmentId, String status) {
		jdbcTemplate.update("INSERT INTO task (robot_id, equipment_id, status, created_at) VALUES (?, ?, ?, now())",
				robotId, equipmentId, status);
	}

	private long insertTaskReturningId(String robotId, String equipmentId, String status) {
		return jdbcTemplate.queryForObject(
				"INSERT INTO task (robot_id, equipment_id, status, created_at) VALUES (?, ?, ?, now()) RETURNING id",
				Long.class, robotId, equipmentId, status);
	}

	private static void await(CountDownLatch latch) {
		try {
			if (!latch.await(10, TimeUnit.SECONDS)) {
				throw new IllegalStateException("10초 안에 풀리지 않았다");
			}
		}
		catch (InterruptedException e) {
			Thread.currentThread().interrupt();
			throw new IllegalStateException(e);
		}
	}

	private static void sleep(long millis) {
		try {
			Thread.sleep(millis);
		}
		catch (InterruptedException e) {
			Thread.currentThread().interrupt();
		}
	}

	private String equipment() {
		return TestEquipment.register(jdbcTemplate, "eq-" + suffix());
	}

	private static String suffix() {
		return UUID.randomUUID().toString().substring(0, 8);
	}

}

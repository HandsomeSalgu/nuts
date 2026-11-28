package com.a201.backend.task;

import java.time.Clock;
import java.time.Instant;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.function.BiFunction;
import java.util.function.Function;
import java.util.function.Supplier;

import org.hibernate.Hibernate;
import org.hibernate.exception.ConstraintViolationException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.interceptor.TransactionAspectSupport;

import com.a201.backend.auth.AppUser;
import com.a201.backend.equipment.EquipmentNotFoundException;
import com.a201.backend.task.TaskConflictException.Reason;

/**
 * 작업 생성과 상태 전이를 DB 에 반영한다 (-138).
 * 로봇 보고는 MQTT 연동이 지시 ID 와 함께 이 서비스로 넘긴다 (통신 규격 v0.2 4장).
 *
 * <p>충돌({@link TaskConflictException})의 트랜잭션 처리:
 * <ul>
 * <li>미리 확인해서 막은 충돌은 DB 를 건드리기 전이라, 부른 쪽 트랜잭션을 롤백시키지 않는다.
 * 이상 이벤트를 저장하면서 작업을 만드는 쪽이 충돌을 받고도 이벤트는 커밋할 수 있다.</li>
 * <li>동시에 들어온 요청을 DB unique index 가 막은 경우에는 DB 트랜잭션이 이미 깨졌으므로 롤백시킨다.</li>
 * </ul>
 *
 * <p>작업을 만들거나 시작했을 때, 로봇 보고를 작업에 반영했을 때, 결과 확인·점검 처리와 운영자 조작을 남겼을 때
 * {@link TaskChanged} 를, 운영자 조작의 결과가 정해지면 {@link OperatorActionChanged} 를 발행한다
 * (관제 실시간 전송, -98).
 */
@Service
@Transactional
public class TaskService {

	/** V2 마이그레이션의 제약 이름. TaskSchemaTests 가 실제 스키마와 같은지 확인한다. */
	static final String UNFINISHED_EQUIPMENT_UK = "task_unfinished_equipment_uk";

	static final String IN_PROGRESS_ROBOT_UK = "task_in_progress_robot_uk";

	static final String ANOMALY_EVENT_UK = "task_anomaly_event_uk";

	/** V6 마이그레이션의 제약 이름. 응답을 기다리는 재개는 작업당 1건이다 */
	static final String PENDING_RESUME_UK = "operator_action_pending_resume_uk";

	/** 같은 시각에 만든 작업도 순서가 바뀌지 않게 id 로 한 번 더 정렬한다 */
	private static final Sort NEWEST_FIRST = Sort.by(Sort.Direction.DESC, "createdAt", "id");

	private static final Logger log = LoggerFactory.getLogger(TaskService.class);

	private final TaskRepository tasks;

	private final Clock clock;

	private final EquipmentRegistry equipmentRegistry;

	private final BoltRegistry boltRegistry;

	private final ApplicationEventPublisher events;

	private final String robotId;

	/** 새로 만드는 작업이 운영자 승인을 거치는지. 이미 만든 작업은 만든 때의 값대로 간다 */
	private final boolean approvalRequired;

	public TaskService(TaskRepository tasks, EquipmentRegistry equipmentRegistry, BoltRegistry boltRegistry,
			Clock clock, ApplicationEventPublisher events, @Value("${a201.robot-id}") String robotId,
			@Value("${a201.approval.required}") boolean approvalRequired) {
		this.tasks = tasks;
		this.equipmentRegistry = equipmentRegistry;
		this.boltRegistry = boltRegistry;
		this.clock = clock;
		this.events = events;
		this.robotId = robotId;
		this.approvalRequired = approvalRequired;
	}

	/**
	 * 작업을 만든다. 설비 ID 는 {@link EquipmentIds#normalize} 로 정규화한다.
	 * 등록되지 않은 설비면 만들지 않는다 (task.equipment_id 외래키, V11).
	 * 같은 설비에 끝나지 않은 작업이 있거나, 같은 이상 이벤트로 이미 만든 작업이 있으면 만들지 않는다.
	 * 체결 볼트 표에 없는 설비도 만든다. 확인할 볼트가 없으니 판정 불가로 끝나 점검 요청이 된다 (task-state.md 4장).
	 *
	 * @throws EquipmentNotFoundException 등록되지 않은 설비. DB 를 건드리기 전이라 부른 쪽 트랜잭션을 롤백시키지 않는다
	 */
	@Transactional(noRollbackFor = { TaskConflictException.class, EquipmentNotFoundException.class })
	public Task create(String equipmentId, Long anomalyEventId) {
		String equipment = EquipmentIds.normalize(equipmentId);
		if (!equipmentRegistry.isRegistered(equipment)) {
			throw new EquipmentNotFoundException(equipment);
		}
		if (tasks.existsByEquipmentIdAndStatusIn(equipment, TaskStatus.UNFINISHED)) {
			throw new TaskConflictException(Reason.EQUIPMENT_BUSY, equipmentBusy(equipment));
		}
		try {
			Task task = Task.create(robotId, equipment, anomalyEventId, boltRegistry.boltsOf(equipment), clock.instant());
			if (approvalRequired) {
				task.requireApproval();
			}
			Task created = tasks.saveAndFlush(task);
			events.publishEvent(new TaskChanged(created.getId()));
			return created;
		}
		catch (DataIntegrityViolationException e) {
			String constraint = violatedConstraint(e);
			if (UNFINISHED_EQUIPMENT_UK.equals(constraint)) {
				throw conflictRejectedByDatabase(Reason.EQUIPMENT_BUSY, equipmentBusy(equipment));
			}
			if (ANOMALY_EVENT_UK.equals(constraint)) {
				// 이벤트 중복은 #102 가 먼저 걸러야 하는 비정상 경우라 DB 제약으로만 막는다
				throw conflictRejectedByDatabase(Reason.ANOMALY_EVENT_USED,
						"이상 이벤트 " + anomalyEventId + " 로 만든 작업이 이미 있다");
			}
			throw e;
		}
	}

	/** 작업과 단계·시도·지시·볼트 기록. 응답은 트랜잭션 밖에서 만들므로(open-in-view: false) 모두 불러 둔다. */
	@Transactional(readOnly = true)
	public Task get(long taskId) {
		return loadRecords(tasks.findWithStepsById(taskId).orElseThrow(() -> new TaskNotFoundException(taskId)));
	}

	/** 작업 목록 항목(API 4.3) 하나. current_step 계산에 쓰는 단계와 지시만 불러 둔다 (관제 task.updated). */
	@Transactional(readOnly = true)
	public Task getSummary(long taskId) {
		Task task = tasks.findById(taskId).orElseThrow(() -> new TaskNotFoundException(taskId));
		task.getSteps().size();
		task.getOrders().size();
		loadPeople(task);
		return task;
	}

	/**
	 * 작업 목록 (API 4.3). 최근 생성 순이다.
	 * 항목의 current_step 은 마지막 지시의 단계로 계산하므로 단계와 지시를 불러 둔다 (페이지의 모든 작업을 각각 한 쿼리로).
	 */
	@Transactional(readOnly = true)
	public Page<Task> search(TaskFilter filter, int page, int size) {
		Page<Task> found = tasks.findAll(filter.toSpecification(), PageRequest.of(page, size, NEWEST_FIRST));
		found.forEach(task -> {
			task.getSteps().size();
			task.getOrders().size();
			loadPeople(task);
		});
		return found;
	}

	/** 작업 상태가 바뀐 기록 (API 4.4 타임라인). 시간순이다. */
	@Transactional(readOnly = true)
	public List<TaskStatusChange> statusChanges(long taskId) {
		Task task = tasks.findById(taskId).orElseThrow(() -> new TaskNotFoundException(taskId));
		return List.copyOf(task.getStatusChanges());
	}

	/** 타임라인(API 4.4)에 쓰는 상태 변경 기록과 운영자 조작을 불러 둔 작업 */
	@Transactional(readOnly = true)
	public Task history(long taskId) {
		Task task = tasks.findById(taskId).orElseThrow(() -> new TaskNotFoundException(taskId));
		task.getStatusChanges().size();
		task.getOperatorActions().forEach(action -> Hibernate.initialize(action.getRequestedBy()));
		loadPeople(task);
		return task;
	}

	/**
	 * 로봇이 맡고 있는(RUNNING·HALTED) 작업. 배포 파이프라인이 "로봇 작업 중"이면 배포를 미루는 데 쓴다.
	 * 로봇 등록 전까지는 설정(a201.robot-id)의 로봇만 안다.
	 */
	@Transactional(readOnly = true)
	public Optional<Task> findInProgress(String robotId) {
		requireRobot(robotId);
		return tasks.findByRobotIdAndStatusIn(robotId, TaskStatus.IN_PROGRESS);
	}

	/** 아는 로봇이 아니면 {@link RobotNotFoundException}. 로봇 등록 전까지는 설정(a201.robot-id)의 로봇만 안다. */
	public void requireRobot(String robotId) {
		if (!this.robotId.equals(robotId)) {
			throw new RobotNotFoundException(robotId);
		}
	}

	/** 로봇 보고의 지시 ID 로 작업을 찾는다 (API 8.1 의 task_id) */
	@Transactional(readOnly = true)
	public Optional<Long> findTaskIdByOrderId(String orderId) {
		return tasks.findTaskIdByOrderId(orderId);
	}

	/**
	 * 로봇이 맡은 작업이 없으면 가장 먼저 만든 PENDING 작업을 시작하고 점검 지시를 돌려준다 (task-state.md 10장).
	 * 로봇이 새 지시를 받을 수 있는지(연결, IDLE)는 부른 쪽(MQTT 연동)이 본다.
	 */
	@Transactional(noRollbackFor = TaskConflictException.class)
	public Optional<RobotOrder> startOldestPending(String robotId) {
		if (tasks.existsByRobotIdAndStatusIn(robotId, TaskStatus.IN_PROGRESS)) {
			return Optional.empty();
		}
		return tasks.findFirstByRobotIdAndStatusOrderByCreatedAtAscIdAsc(robotId, TaskStatus.PENDING)
			.map(task -> start(task.getId()));
	}

	/** cutoff 이전에 보냈고 아직 수락·거절이 없는 지시. 보낸 순서대로 (통신 규격 6.1 응답 없음) */
	@Transactional(readOnly = true)
	public List<SentOrder> ordersSentBefore(Instant cutoff) {
		return tasks.findOrdersSentBefore(OrderStatus.SENT, cutoff);
	}

	/** cutoff 이전에 보냈고 아직 결과가 없는 즉시 명령. 보낸 순서대로 (통신 규격 6.1 응답 없음) */
	@Transactional(readOnly = true)
	public List<SentInstantAction> instantActionsSentBefore(Instant cutoff) {
		return tasks.findInstantActionsSentBefore(OperatorActionResult.PENDING, cutoff);
	}

	/** PENDING 작업을 시작하고 로봇에 보낼 점검 지시를 돌려준다. */
	@Transactional(noRollbackFor = TaskConflictException.class)
	public RobotOrder start(long taskId) {
		Task task = lock(taskId);
		if (tasks.existsByRobotIdAndStatusIn(task.getRobotId(), TaskStatus.IN_PROGRESS)) {
			throw new TaskConflictException(Reason.ROBOT_BUSY, robotBusy(task.getRobotId()));
		}
		RobotOrder order = task.start(clock.instant());
		try {
			tasks.flush();
		}
		catch (DataIntegrityViolationException e) {
			if (IN_PROGRESS_ROBOT_UK.equals(violatedConstraint(e))) {
				throw conflictRejectedByDatabase(Reason.ROBOT_BUSY, robotBusy(task.getRobotId()));
			}
			throw e;
		}
		events.publishEvent(new TaskChanged(taskId));
		return order;
	}

	/**
	 * 사람이 작업 결과를 확인했다 (FR-19, API 4.8). COMPLETED 작업에 한 번만 남긴다.
	 * 두 사람이 동시에 남기지 않게 행을 잠그고 확인한다. 응답(4.2)에 쓰도록 기록을 모두 불러 돌려준다.
	 *
	 * @param userId 확인한 운영자 (로그인한 계정)
	 */
	public Task review(long taskId, boolean passed, String note, long userId) {
		AppUser by = operator(userId);
		Task task = lock(taskId);
		task.review(passed, note, by, clock.instant());
		events.publishEvent(new TaskChanged(taskId));
		return loadRecords(task);
	}

	/** 점검 요청을 처리했다 (FR-04, API 5.2). ESCALATED 작업에 한 번만 남긴다. 나머지(처리한 운영자 포함)는 {@link #review} 와 같다. */
	public Task resolveInspection(long taskId, String note, long userId) {
		AppUser by = operator(userId);
		Task task = lock(taskId);
		task.resolveInspection(note, by, clock.instant());
		events.publishEvent(new TaskChanged(taskId));
		return loadRecords(task);
	}

	/**
	 * 운영자가 정비를 승인하거나 거절했다 (API 4.13). 승인을 기다리는 진행 중인 작업에 한 번만 남긴다.
	 * 커밋한 뒤 부른 쪽이 정비 지시(승인)나 복귀 지시(거절)를 보낸다. 작업 흐름을 정하는 것이라 사람 리뷰 2인 대상이다.
	 *
	 * @param userId 승인·거절한 운영자 (로그인한 계정)
	 */
	public ApprovalDecision decideApproval(long taskId, boolean approved, String note, long userId) {
		AppUser by = operator(userId);
		Task task = lock(taskId);
		RobotOrder order = task.decideApproval(approved, note, by, clock.instant());
		events.publishEvent(new TaskChanged(taskId));
		return new ApprovalDecision(task.getRobotId(), order);
	}

	/**
	 * 승인·거절 뒤 로봇에 보낼 지시.
	 *
	 * @param order 승인이면 첫 정비 지시, 거절이면 복귀 지시
	 */
	public record ApprovalDecision(String robotId, RobotOrder order) {

	}

	/**
	 * 운영자가 중단했다 (FR-23, API 4.5). 작업을 HALTED(STOP_REQUESTED)로 바꾸고 조작을 남긴다.
	 * 커밋한 뒤 부른 쪽이 즉시 명령 pause 를 보낸다. 작업 상태 전이라 사람 리뷰 2인 대상이다.
	 *
	 * @param userId 조작한 운영자 (로그인한 계정)
	 */
	public OperatorRequest stop(long taskId, long userId) {
		AppUser by = operator(userId);
		Task task = lock(taskId);
		return recordOperatorAction(task, task.requestStop(clock.instant()), null, by);
	}

	/**
	 * 운영자가 재개를 요청했다 (D10, API 4.6). 멈춘 작업인데 로봇이 연결되어 있지 않거나 로봇 state 를 받은 적이 없으면
	 * 받지 않는다 (ROBOT_OFFLINE). 무엇을 보낼지는 로봇 state 도 보고 정한다 ({@link Task#requestResume}).
	 * 커밋한 뒤 부른 쪽이 즉시 명령 resume 이나 새 지시를 보낸다. 작업 상태 전이라 사람 리뷰 2인 대상이다.
	 * 재개 요청이 동시에 두 번 들어와도 작업 행을 잠가 하나는 미리 막고, 그래도 겹치면 {@link #PENDING_RESUME_UK} 가 막는다.
	 *
	 * @param userId 조작한 운영자 (로그인한 계정)
	 * @param robots 로봇 ID 로 그 로봇의 지금 모습을 알려준다 (로봇 연결 상태와 state 는 MQTT 연동이 안다)
	 */
	public OperatorRequest resume(long taskId, long userId, Function<String, RobotView> robots) {
		AppUser by = operator(userId);
		Task task = lock(taskId);
		RobotView robot = robots.apply(task.getRobotId());
		if (task.getStatus() == TaskStatus.HALTED && !robot.reliable()) {
			throw new TaskConflictException(Reason.ROBOT_OFFLINE, "로봇 " + task.getRobotId()
					+ (robot.connected() ? " 의 state 를 받지 못해" : " 이 연결되어 있지 않아") + " 재개할 수 없다");
		}
		Task.ResumeRequest request = task.requestResume(robot, clock.instant());
		try {
			return recordOperatorAction(task, request.action(), request.order(), by);
		}
		catch (DataIntegrityViolationException e) {
			if (PENDING_RESUME_UK.equals(violatedConstraint(e))) {
				throw conflictRejectedByDatabase(Reason.RESUME_PENDING, "작업 " + taskId + " 에 응답을 기다리는 재개 요청이 있다");
			}
			throw e;
		}
	}

	/**
	 * 운영자가 종료했다 (API 4.7). 마지막 지시가 살아 있으면 커밋한 뒤 부른 쪽이 즉시 명령 cancel 을 보낸다.
	 * 로봇 state 에서 그 지시가 이미 끝났거나 없으면 보내지 않는다 ({@link Task#requestAbort}).
	 *
	 * @param userId 조작한 운영자 (로그인한 계정)
	 * @param robots 로봇 ID 로 그 로봇의 지금 모습을 알려준다
	 */
	public OperatorRequest abort(long taskId, long userId, Function<String, RobotView> robots) {
		AppUser by = operator(userId);
		Task task = lock(taskId);
		return recordOperatorAction(task, task.requestAbort(robots.apply(task.getRobotId()), clock.instant()), null, by);
	}

	/**
	 * 로봇 state 에 이 지시가 ACCEPTED·RUNNING 으로 보인다. 그 작업이 멈춰 있으면 서버가 pause 를 보낸다
	 * (통신 규격 6.4, {@link Task#requestHaltedOrderPause}). 커밋한 뒤 부른 쪽이 즉시 명령 pause 를 보낸다.
	 * 로봇 정지 명령이라 사람 리뷰 2인 대상이다.
	 *
	 * 지시마다 수락할 때 불리므로 작업이 멈춰 있을 때만 잠근다.
	 *
	 * @return 보낼 pause. 모르는 지시이거나 작업이 멈춰 있지 않거나 보내지 않을 때면 empty
	 */
	public Optional<OperatorRequest> pauseHaltedOrder(String orderId) {
		if (tasks.findTaskStatusByOrderId(orderId).filter(TaskStatus.HALTED::equals).isEmpty()) {
			return Optional.empty();
		}
		Optional<Long> taskId = tasks.findTaskIdByOrderId(orderId);
		if (taskId.isEmpty()) {
			return Optional.empty();
		}
		Task task = lock(taskId.get());
		Optional<OperatorAction> pause = task.requestHaltedOrderPause(orderId, clock.instant());
		if (pause.isEmpty()) {
			return Optional.empty();
		}
		log.warn("작업 {} 은 멈춰 있는데 로봇 {} 이 지시 {} 를 실행하고 있어 pause 를 보낸다", task.getId(), task.getRobotId(),
				orderId);
		return Optional.of(recordOperatorAction(task, pause.get(), null, null));
	}

	/**
	 * 로봇이 즉시 명령을 처리했다 (state 의 actionStates, 통신 규격 4.5). 재개가 받아들여져 보낼 지시가 생기면 함께 돌려준다.
	 *
	 * @param actionId 즉시 명령 ID. 서버가 만든 ID(ia-{조작 id})가 아니거나 모르는 조작이면 무시한다
	 * @param accepted FINISHED 면 true, FAILED 면 false
	 */
	public EventHandling recordActionResult(String actionId, boolean accepted, String reason) {
		return onOperatorAction(actionId,
				(task, id, now) -> task.recordActionResult(id, accepted, reason, now));
	}

	/** 즉시 명령을 보낸 지 정한 시간 안에 결과가 없었다 (통신 규격 6.1). 작업 상태는 바꾸지 않는다 */
	public EventHandling markActionNoAck(String actionId) {
		return onOperatorAction(actionId, (task, id, now) -> task.markActionNoAck(id, now));
	}

	/** 로봇이 지시를 수락했다 (통신 규격 4.2 state). */
	public EventHandling acceptOrder(String orderId) {
		return onOrder(orderId, () -> "수락", (task, now) -> task.acceptOrder(orderId, now));
	}

	/** 로봇이 지시를 거절했다 (통신 규격 4.2 rejectedOrder). */
	public EventHandling rejectOrder(String orderId, String reason) {
		return onOrder(orderId, () -> "거절(" + reason + ")", (task, now) -> task.rejectOrder(orderId, reason, now));
	}

	/** 정한 시간 안에 지시의 수락·거절이 없었다 (통신 규격 6.1). */
	public EventHandling markNoResponse(String orderId) {
		return onOrder(orderId, () -> "응답 없음", (task, now) -> task.markNoResponse(orderId, now));
	}

	/** 로봇이 단계를 시작했다 (STEP_STARTED). */
	public EventHandling recordStepStarted(String orderId, int stepSeq, StepType action, Instant startedAt) {
		return onOrder(orderId, () -> "단계 " + stepSeq + " " + action + " 시작",
				(task, now) -> task.recordStepStarted(orderId, stepSeq, action, startedAt, now));
	}

	/** 로봇이 단계를 끝냈다 (STEP_FINISHED). */
	public EventHandling recordStepFinished(String orderId, StepReport report) {
		return onOrder(orderId, () -> "단계 " + report.stepSeq() + " " + report.action() + " " + report.result(),
				(task, now) -> task.recordStepFinished(orderId, report, now));
	}

	/** 로봇이 볼트 하나를 확인했다 (INSPECTION_RESULT). */
	public EventHandling recordInspection(String orderId, InspectionReport report) {
		return onOrder(orderId, () -> "볼트 확인 " + report.boltId(),
				(task, now) -> task.recordInspection(orderId, report, now));
	}

	/** 로봇이 볼트 하나를 체결했다 (FASTEN_RESULT). */
	public EventHandling recordFasten(String orderId, FastenReport report) {
		return onOrder(orderId, () -> "체결 " + report.boltId(), (task, now) -> task.recordFasten(orderId, report, now));
	}

	/** 로봇이 지시를 끝냈지만 남은 이벤트를 기다리느라 판단을 미룬다 (ORDER_FINISHED 보류). 수락으로 본다. */
	public EventHandling recordFinishHeld(String orderId) {
		return onOrder(orderId, () -> "지시 끝 보류", (task, now) -> task.recordFinishHeld(orderId, now));
	}

	/**
	 * 로봇 state 에 이 지시가 끝났다고 보였다 (통신 규격 6.4). 끝 보고(ORDER_FINISHED)를 기다리기 시작한 때로 남긴다.
	 * 보통은 끝 보고가 먼저 와서 이미 끝난 지시라, 남길 것이 있을 때만 작업을 잠근다.
	 * 화면에 보이는 것은 바뀌지 않아 관제에 알리지 않는다.
	 */
	public void noteOrderFinishSeen(String orderId) {
		if (!tasks.existsAliveOrderWithoutFinishSeen(orderId, OrderStatus.ALIVE)) {
			return;
		}
		tasks.findTaskIdByOrderId(orderId)
			.map(this::lock)
			.ifPresent(task -> task.noteOrderFinishSeen(orderId, clock.instant()));
	}

	/** cutoff 이전에 로봇이 끝냈다고 알렸는데 끝 보고가 없고 아직 표시하지 않은 지시. 본 순서대로 (통신 규격 6.4) */
	@Transactional(readOnly = true)
	public List<String> ordersAwaitingResultSince(Instant cutoff) {
		return tasks.findOrderIdsAwaitingResultSince(OrderStatus.ALIVE, TaskStatus.IN_PROGRESS, cutoff);
	}

	/**
	 * 로봇은 지시를 끝냈다고 알리는데 끝 보고가 정한 시간 안에 오지 않았다 (통신 규격 6.4, API 4.2 order_result_overdue,
	 * #192). 작업에 표시하고 관제에 알린다. 작업 상태는 바꾸지 않는다.
	 *
	 * @return 표시했으면 true. 그사이 끝 보고가 왔거나 작업이 끝났으면 false
	 */
	public boolean markOrderResultOverdue(String orderId) {
		Optional<Long> taskId = tasks.findTaskIdByOrderId(orderId);
		if (taskId.isEmpty()) {
			return false;
		}
		Task task = lock(taskId.get());
		if (!task.markOrderResultOverdue(orderId, clock.instant())) {
			return false;
		}
		events.publishEvent(new TaskChanged(task.getId()));
		return true;
	}

	/** 로봇이 지시를 끝냈다 (ORDER_FINISHED). 이어서 보낼 지시가 있으면 함께 돌려준다. */
	public EventHandling finishOrder(String orderId, OrderReport report) {
		return onOrder(orderId, () -> "지시 끝 " + report.result(),
				(task, now) -> task.finishOrder(orderId, report, now));
	}

	/**
	 * 지시 ID 로 작업을 찾아 잠그고 보고를 반영한다. 모르는 지시이거나 무시한 보고는 로그를 남긴다.
	 *
	 * @param event 로그에 남길 보고 설명. 무시할 때만 만든다
	 */
	private EventHandling onOrder(String orderId, Supplier<String> event,
			BiFunction<Task, Instant, EventHandling> apply) {
		Optional<Long> taskId = tasks.findTaskIdByOrderId(orderId);
		if (taskId.isEmpty()) {
			log.warn("모르는 지시 {} 의 보고를 무시했다: {}", orderId, event.get());
			return EventHandling.ignored();
		}
		Task task = lock(taskId.get());
		Instant now = clock.instant();
		EventHandling handling = apply.apply(task, now);
		if (handling.kind() == EventHandling.Kind.IGNORED) {
			log.warn("작업 {} 지시 {} 의 보고를 무시했다: {}, 작업 상태={}", task.getId(), orderId, event.get(),
					task.getStatus());
		}
		// 기록만 한 보고(멈춘 작업, 지난 지시)도 알린다. 작업 상태는 그대로여도 단계 상태가 바뀌어 진행 중인 단계가 달라질 수 있다
		if (handling.kind() != EventHandling.Kind.IGNORED) {
			events.publishEvent(new TaskChanged(task.getId()));
		}
		// 새 지시로 재개한 조작은 그 지시가 수락·거절·응답 없음이 될 때 결과가 정해진다
		task.settleResumeOrders(now).forEach(action -> events.publishEvent(OperatorActionChanged.of(action)));
		return handling;
	}

	/**
	 * 즉시 명령 ID 로 운영자 조작과 작업을 찾아 잠그고 로봇 응답을 반영한다.
	 * 모르는 ID 는 로그를 남긴다. 이미 반영한 결과는 state 가 1Hz 로 같은 값을 다시 보내므로 로그 없이 무시한다.
	 */
	private EventHandling onOperatorAction(String actionId, OperatorActionApply apply) {
		Optional<Long> operatorActionId = OperatorAction.idOf(actionId);
		Optional<Long> taskId = operatorActionId.flatMap(tasks::findTaskIdByOperatorActionId);
		if (taskId.isEmpty()) {
			log.warn("모르는 즉시 명령 {} 의 결과를 무시했다", actionId);
			return EventHandling.ignored();
		}
		Task task = lock(taskId.get());
		EventHandling handling = apply.apply(task, operatorActionId.get(), clock.instant());
		if (handling.kind() != EventHandling.Kind.IGNORED) {
			events.publishEvent(OperatorActionChanged.of(task.findOperatorAction(operatorActionId.get())));
		}
		if (handling.kind() == EventHandling.Kind.APPLIED) {
			events.publishEvent(new TaskChanged(task.getId()));
		}
		return handling;
	}

	/** 조작 id 를 받으려고 바로 반영하고(즉시 명령 ID 에 쓴다) 관제에 알린다 */
	/** @param by 조작한 운영자. 서버가 보낸 pause 면 null */
	private OperatorRequest recordOperatorAction(Task task, OperatorAction action, RobotOrder order, AppUser by) {
		if (by != null) {
			action.requestedBy(by);
		}
		tasks.flush();
		events.publishEvent(new TaskChanged(task.getId()));
		if (!action.isPending()) {
			events.publishEvent(OperatorActionChanged.of(action));
		}
		return OperatorRequest.of(task, action, order);
	}

	@FunctionalInterface
	private interface OperatorActionApply {

		EventHandling apply(Task task, long operatorActionId, Instant now);

	}

	/** DB 가 막은 제약의 이름 (소문자). Hibernate 가 이름을 알려주지 않으면 null */
	static String violatedConstraint(DataIntegrityViolationException e) {
		for (Throwable cause = e; cause != null; cause = cause.getCause()) {
			if (cause instanceof ConstraintViolationException violation && violation.getConstraintName() != null) {
				return violation.getConstraintName().toLowerCase(Locale.ROOT);
			}
		}
		return null;
	}

	/** DB 트랜잭션이 깨졌으므로 부른 쪽 트랜잭션도 롤백되게 표시하고 충돌을 알린다. */
	private static TaskConflictException conflictRejectedByDatabase(Reason reason, String message) {
		TransactionAspectSupport.currentTransactionStatus().setRollbackOnly();
		return new TaskConflictException(reason, message);
	}

	private static String equipmentBusy(String equipmentId) {
		return "설비 " + equipmentId + " 에 끝나지 않은 작업이 있다";
	}

	private static String robotBusy(String robotId) {
		return "로봇 " + robotId + " 이 다른 작업을 맡고 있다";
	}

	/** 응답을 트랜잭션 밖에서 만들 수 있게 단계·시도·지시·볼트 기록을 불러 둔다 */
	private static Task loadRecords(Task task) {
		// 시도가 가리키는 지시가 이미 불러온 것을 쓰도록 지시를 먼저 불러 둔다
		task.getOrders().size();
		task.getBolts().size();
		// 모든 단계의 시도가 default_batch_fetch_size 로 한 쿼리에 모여 온다
		task.getSteps().forEach(step -> step.getAttempts().forEach(TaskStepAttempt::getOrderId));
		loadPeople(task);
		return task;
	}

	/**
	 * 결과 확인·점검 처리와 정비 승인·거절을 남긴 운영자를 불러 둔다. 칼럼은 EAGER 지만 엔티티 그래프로 읽으면
	 * (findWithStepsById) 그래프 밖의 연관은 LAZY 로 다뤄져 프록시로 남는다.
	 */
	private static void loadPeople(Task task) {
		if (task.getReview() != null) {
			Hibernate.initialize(task.getReview().getReviewedBy());
		}
		if (task.getInspectionResolution() != null) {
			Hibernate.initialize(task.getInspectionResolution().getResolvedBy());
		}
		if (task.getApproval() != null) {
			Hibernate.initialize(task.getApproval().getDecidedBy());
		}
	}

	/**
	 * 기록에 남길 운영자. 세션의 계정은 요청마다 DB 에서 다시 확인하고(AccountRefreshFilter)
	 * 계정은 지우지 않으므로 없을 수 없다. 조회가 쌓인 변경을 먼저 내보내지(auto flush) 않도록 작업을 바꾸기 전에 부른다.
	 */
	private AppUser operator(long userId) {
		return tasks.findOperator(userId).orElseThrow(() -> new IllegalStateException("계정 " + userId + " 이 없다"));
	}

	private Task lock(long taskId) {
		return tasks.findByIdForUpdate(taskId).orElseThrow(() -> new TaskNotFoundException(taskId));
	}

}

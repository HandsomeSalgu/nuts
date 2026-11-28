package com.a201.backend.task;

import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.stream.IntStream;

import jakarta.persistence.CascadeType;
import jakarta.persistence.Column;
import jakarta.persistence.Embedded;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.OneToMany;
import jakarta.persistence.OrderBy;
import jakarta.persistence.Table;
import jakarta.persistence.Version;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import com.a201.backend.auth.AppUser;

/**
 * 작업 하나와 그 상태 머신 (FR-05, FR-07, FR-08, D10).
 * 작업 1건은 로봇 지시 여러 개로 진행한다: 점검 → 판정 → 정비(비트마다 1건) → 복귀 (통신 규격 v0.2).
 * 상태 전이는 이 클래스의 메서드로만 일어나고, 허용 여부는 {@link TaskStatus#canTransitionTo} 가 정한다.
 * 전이도와 규칙은 Docs/spec/task-state.md 에 정리했다.
 */
@Entity
@Table(name = "task")
public class Task {

	private static final Logger log = LoggerFactory.getLogger(Task.class);

	/** 복귀 지시의 이동 목표 (통신 규격 5.1). 이름은 RS 확인 */
	static final String HOME = "home";

	/** 볼트 확인 방법 (통신 규격 5.2) */
	static final String TORQUE_MARK = "TORQUE_MARK";

	@Id
	@GeneratedValue(strategy = GenerationType.IDENTITY)
	private Long id;

	@Column(nullable = false)
	private String robotId;

	@Column(nullable = false)
	private String equipmentId;

	private Long anomalyEventId;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private TaskStatus status;

	/** 점검 지시 뒤 서버 판정. 판정 전에는 null */
	@Enumerated(EnumType.STRING)
	private InspectionVerdict inspectionVerdict;

	@Enumerated(EnumType.STRING)
	private FailureCode haltReason;

	@Column(nullable = false)
	private Instant createdAt;

	private Instant startedAt;

	private Instant finishedAt;

	/** 사람 결과 확인 (FR-19). COMPLETED 작업에만 있고, 확인 전에는 null */
	@Embedded
	private TaskReview review;

	/** 점검 요청 처리 (FR-04). ESCALATED 작업에만 있고, 처리 전에는 null */
	@Embedded
	private InspectionResolution inspectionResolution;

	/**
	 * 판정이 풀림이면 정비 지시 전에 운영자 승인을 거치는 작업인지. 작업을 만들 때 설정에서 옮겨 두고
	 * 바꾸지 않는다. 설정을 꺼도 이미 만든 작업은 만든 때의 값대로 간다.
	 */
	@Column(nullable = false)
	private boolean approvalRequired;

	/** 진행 중인 서버 단계 (task-state.md 7장). 없으면 null. 작업이 끝나면 비운다 */
	@Enumerated(EnumType.STRING)
	private ServerStage serverStage;

	private Instant serverStageStartedAt;

	/** 운영자의 정비 승인·거절. 승인을 거치지 않는 작업이거나 아직 정하지 않았으면 null */
	@Embedded
	private TaskApproval approval;

	@Version
	private long version;

	@OneToMany(mappedBy = "task", cascade = CascadeType.ALL, orphanRemoval = true)
	@OrderBy("seq")
	private List<TaskStep> steps = new ArrayList<>();

	@OneToMany(mappedBy = "task", cascade = CascadeType.ALL, orphanRemoval = true)
	@OrderBy("id")
	private List<TaskOrder> orders = new ArrayList<>();

	@OneToMany(mappedBy = "task", cascade = CascadeType.ALL, orphanRemoval = true)
	@OrderBy("id")
	private List<TaskBolt> bolts = new ArrayList<>();

	@OneToMany(mappedBy = "task", cascade = CascadeType.ALL, orphanRemoval = true)
	@OrderBy("id")
	private List<TaskStatusChange> statusChanges = new ArrayList<>();

	@OneToMany(mappedBy = "task", cascade = CascadeType.ALL, orphanRemoval = true)
	@OrderBy("id")
	private List<OperatorAction> operatorActions = new ArrayList<>();

	protected Task() {
	}

	/**
	 * 작업을 만든다. 통신 규격 D-8 대로 점검 지시의 단계만 두고, 정비·복귀 단계는 판정 뒤에 붙인다.
	 * 체결 볼트 표의 볼트와 비트는 이때 옮겨 두고 이 작업 동안 쓴다.
	 */
	public static Task create(String robotId, String equipmentId, Long anomalyEventId, List<BoltRegistry.Bolt> bolts,
			Instant now) {
		Task task = new Task();
		task.robotId = Objects.requireNonNull(robotId, "robotId");
		task.equipmentId = Objects.requireNonNull(equipmentId, "equipmentId");
		task.anomalyEventId = anomalyEventId;
		task.status = TaskStatus.PENDING;
		task.createdAt = now;
		task.statusChanges.add(new TaskStatusChange(task, now, null, TaskStatus.PENDING, null));
		bolts.forEach(bolt -> task.bolts.add(TaskBolt.registered(task, bolt.boltId(), bolt.bitId())));
		List<String> boltIds = task.bolts.stream().map(TaskBolt::getBoltId).toList();
		task.addStep(StepType.NAVIGATE, OrderType.INSPECTION, params("target", task.dockTarget()));
		task.addStep(StepType.DOCK, OrderType.INSPECTION, params("equipmentId", equipmentId));
		task.addStep(StepType.CHECK_BOLT, OrderType.INSPECTION, params("boltIds", boltIds, "method", TORQUE_MARK));
		return task;
	}

	/**
	 * 이 작업은 판정이 풀림이면 정비 지시 전에 운영자 승인을 거친다. 작업을 만든 직후, 시작하기 전에만 정한다.
	 * 부르지 않은 작업은 판정 직후 바로 정비 지시를 보낸다.
	 */
	public void requireApproval() {
		requireStatus(TaskStatus.PENDING, "승인 단계 설정");
		approvalRequired = true;
	}

	/** PENDING 작업을 시작하고 점검 지시를 돌려준다. 로봇이 거절하거나 응답하지 않으면 다시 멈춘다. */
	public RobotOrder start(Instant now) {
		requireStatus(TaskStatus.PENDING, "시작");
		transitionTo(TaskStatus.RUNNING, null, now);
		startedAt = now;
		return dispatchFrom(1, now);
	}

	/**
	 * 로봇이 지시를 수락했다 (state 의 orderId). 작업 상태는 바꾸지 않는다.
	 * 응답 없음으로 멈춘 뒤 늦게 수락된 것도 기록한다. 그래서 멈춘 작업인데 로봇이 움직이면 {@link #requestHaltedOrderPause}
	 * 로 멈춘다 (통신 규격 6.4).
	 */
	public EventHandling acceptOrder(String orderId, Instant now) {
		TaskOrder order = findOrder(orderId);
		if (order == null || !order.accept(now)) {
			return EventHandling.ignored();
		}
		return isCurrent(order) ? EventHandling.applied(null) : EventHandling.recordedOnly();
	}

	/** 로봇이 지시를 거절했다 (state 의 rejectedOrder). 진행 중인 지시면 멈춘다. */
	public EventHandling rejectOrder(String orderId, String reason, Instant now) {
		TaskOrder order = findOrder(orderId);
		if (order == null || !order.reject(reason, now)) {
			return EventHandling.ignored();
		}
		if (!isCurrent(order)) {
			return EventHandling.recordedOnly();
		}
		enterHalted(FailureCode.ORDER_REJECTED, now);
		return EventHandling.applied(null);
	}

	/** 정한 시간 안에 지시의 수락·거절이 없었다 (통신 규격 6.1). 진행 중인 지시면 멈춘다. 다시 보내지 않는다. */
	public EventHandling markNoResponse(String orderId, Instant now) {
		TaskOrder order = findOrder(orderId);
		if (order == null || !order.markNoResponse()) {
			return EventHandling.ignored();
		}
		if (!isCurrent(order)) {
			return EventHandling.recordedOnly();
		}
		enterHalted(FailureCode.NO_RESPONSE, now);
		return EventHandling.applied(null);
	}

	/**
	 * 로봇이 단계를 시작했다 (STEP_STARTED). 단계 기록만 바꾸고 작업 상태는 바꾸지 않는다.
	 * 단계 보고가 왔으면 로봇이 지시를 받은 것이므로 수락으로도 본다 (통신 규격 6.1).
	 */
	public EventHandling recordStepStarted(String orderId, int stepSeq, StepType action, Instant startedAt,
			Instant now) {
		TaskOrder order = findOrder(orderId);
		TaskStep step = order == null ? null : stepIn(order, stepSeq);
		if (step == null || step.getStep() != action) {
			return EventHandling.ignored();
		}
		order.accept(now);
		if (!step.start(order, startedAt, isLatestFor(order, step))) {
			return EventHandling.ignored();
		}
		return isCurrent(order) ? EventHandling.applied(null) : EventHandling.recordedOnly();
	}

	/**
	 * 로봇이 단계를 끝냈다 (STEP_FINISHED). 단계 기록만 바꾸고 작업 상태는 바꾸지 않는다.
	 * 실패해도 여기서는 멈추지 않는다. 멈춤과 다음 판단은 지시가 끝났을 때 한다 ({@link #finishOrder}).
	 * 단계 보고가 왔으면 로봇이 지시를 받은 것이므로 수락으로도 본다 (통신 규격 6.1).
	 */
	public EventHandling recordStepFinished(String orderId, StepReport report, Instant now) {
		TaskOrder order = findOrder(orderId);
		TaskStep step = order == null ? null : stepIn(order, report.stepSeq());
		if (step == null || step.getStep() != report.action()) {
			return EventHandling.ignored();
		}
		order.accept(now);
		if (!step.finish(order, report, now, isLatestFor(order, step))) {
			return EventHandling.ignored();
		}
		return isCurrent(order) ? EventHandling.applied(null) : EventHandling.recordedOnly();
	}

	/**
	 * 로봇이 볼트 하나를 확인했다 (INSPECTION_RESULT). 점검 지시면 판정에 쓸 결과로, 정비 지시면 정비 뒤 확인으로 남긴다.
	 * 점검 때 체결 볼트 표에 없는 볼트가 오면 등록되지 않은 볼트로 남겨 판정 불가로 본다.
	 * 판정한 뒤에 오거나 지난 지시에서 온 결과, 그 정비 지시에 없는 볼트의 결과는 받지 않는다. 판정과 기록이 어긋나지 않게 한다.
	 */
	public EventHandling recordInspection(String orderId, InspectionReport report, Instant now) {
		TaskOrder order = findOrder(orderId);
		if (order == null) {
			return EventHandling.ignored();
		}
		TaskBolt bolt = findBolt(report.boltId());
		switch (order.getOrderType()) {
			case INSPECTION -> {
				if (order != latestOrder() || inspectionVerdict != null) {
					return EventHandling.ignored();
				}
				if (bolt == null) {
					bolt = TaskBolt.unregistered(this, report.boltId());
					bolts.add(bolt);
				}
				bolt.recordInspection(report, now);
			}
			case MAINTENANCE -> {
				if (!isLatestGroupOrder(order) || !boltsIn(order, StepType.CHECK_BOLT).contains(report.boltId())) {
					return EventHandling.ignored();
				}
				bolt.recordRecheck(report);
			}
			case RETURN -> {
				return EventHandling.ignored();
			}
		}
		return isCurrent(order) ? EventHandling.applied(null) : EventHandling.recordedOnly();
	}

	/** 로봇이 볼트 하나를 체결했다 (FASTEN_RESULT). 그 정비 지시가 체결하는 볼트만 받는다. */
	public EventHandling recordFasten(String orderId, FastenReport report, Instant now) {
		TaskOrder order = findOrder(orderId);
		if (order == null || order.getOrderType() != OrderType.MAINTENANCE || !isLatestGroupOrder(order)
				|| !boltsIn(order, StepType.FASTEN).contains(report.boltId())) {
			return EventHandling.ignored();
		}
		findBolt(report.boltId()).recordFasten(report, now);
		return isCurrent(order) ? EventHandling.applied(null) : EventHandling.recordedOnly();
	}

	/**
	 * 로봇이 지시를 끝냈다고 알렸지만 그 지시의 다른 이벤트를 다 받지 못해 판단을 미룬다 (ORDER_FINISHED 보류, 통신 규격 4.3).
	 * 로봇이 지시를 받은 것이므로 수락으로 본다. 미루는 동안 응답 없음으로 멈추지 않게 한다 (통신 규격 6.1).
	 * 판단은 남은 이벤트를 받거나 기다린 시간이 다 된 뒤 {@link #finishOrder} 에서 한다.
	 */
	public EventHandling recordFinishHeld(String orderId, Instant now) {
		TaskOrder order = findOrder(orderId);
		if (order == null) {
			return EventHandling.ignored();
		}
		order.accept(now);
		return isCurrent(order) ? EventHandling.applied(null) : EventHandling.recordedOnly();
	}

	/**
	 * 로봇 state 에 이 지시가 끝났다고(COMPLETED·FAILED·CANCELLED) 보였다 (통신 규격 6.4). 끝 보고(ORDER_FINISHED)를
	 * 기다리기 시작한 때로, 처음 본 때만 남긴다. 작업 상태도 지시 상태도 바꾸지 않는다. 다음 판단은 끝 보고를 받아야 한다.
	 *
	 * @return 남겼으면 true. 모르는 지시이거나, 이미 끝났거나, 이미 남겼으면 false
	 */
	public boolean noteOrderFinishSeen(String orderId, Instant now) {
		TaskOrder order = findOrder(orderId);
		return order != null && order.noteFinishSeen(now);
	}

	/**
	 * 로봇은 지시를 끝냈다고 알리는데 끝 보고가 정한 시간 안에 오지 않았다 (통신 규격 6.4).
	 * 관제에 알리는 표시만 남기고 작업 상태는 바꾸지 않는다. 로봇이 맡고 있는 작업(RUNNING·HALTED)의 마지막 지시만 표시한다.
	 *
	 * @return 표시했으면 true. 그사이 끝 보고가 왔거나, 다른 지시를 보냈거나, 작업이 끝났으면 false
	 */
	public boolean markOrderResultOverdue(String orderId, Instant now) {
		TaskOrder order = findOrder(orderId);
		return order != null && TaskStatus.IN_PROGRESS.contains(status) && order == latestOrder()
				&& order.markResultOverdue(now);
	}

	/**
	 * 로봇이 지시를 끝냈다 (ORDER_FINISHED). 작업의 다음 판단은 여기서 한다.
	 * 그 지시의 이벤트를 다 받은 뒤에 부른다 (통신 규격 4.3 eventCount).
	 * 작업이 멈춰 있는 동안 끝난 지시는 기록만 하고, 재개할 때 이어서 판단한다 ({@link #resume}).
	 */
	public EventHandling finishOrder(String orderId, OrderReport report, Instant now) {
		TaskOrder order = findOrder(orderId);
		if (order == null || !order.finish(report, now)) {
			return EventHandling.ignored();
		}
		if (!isCurrent(order)) {
			return EventHandling.recordedOnly();
		}
		return switch (report.result()) {
			case FAILED -> {
				// FR-08: 실패하면 후속 지시를 보내지 않는다
				enterHalted(report.failureCode(), now);
				yield EventHandling.applied(null);
			}
			case CANCELLED -> {
				// 서버는 종료할 때만 cancel 을 보내므로, 진행 중에 온 취소는 서버가 모르는 취소다
				enterHalted(FailureCode.INTERNAL_ERROR, now);
				yield EventHandling.applied(null);
			}
			case COMPLETED -> EventHandling.applied(proceedAfter(order, now));
		};
	}

	/**
	 * 진행 중인 작업을 로봇의 결과 보고 없이 멈춘 것으로 기록한다 (중단 요청 등).
	 * 실행 중이던 단계가 있으면 그 시도에도 이유와 시각을 남긴다 (FR-08, FR-20).
	 * 신호를 받아 이 메서드를 부르는 쪽은 #98 에서 붙인다.
	 */
	public void halt(FailureCode reason, Instant now) {
		Objects.requireNonNull(reason, "reason");
		enterHalted(reason, now);
		TaskStep step = currentStep();
		if (step != null) {
			step.stop(reason, now);
		}
	}

	/**
	 * 재개한다. 멈춘 곳부터 다시 하고, 로봇에 보낼 지시가 있으면 돌려준다 (D10, task-state.md 5장).
	 * <ul>
	 * <li>마지막 지시가 살아 있으면(로봇 일시정지) 보낼 지시가 없다. 로봇이 즉시 명령 resume 을 받아들인 뒤에 부른다.</li>
	 * <li>정비 뒤 확인에 실패했으면(BOLT_CHECK_FAILED) 그 정비 지시를 다시 보낸다.</li>
	 * <li>마지막 지시가 성공했으면(중단과 완료가 엇갈림) 그 지시 뒤의 판단을 이어서 한다.</li>
	 * <li>마지막 지시가 실패·취소·거절·응답 없음으로 끝났으면 그 지시에서 성공하지 않은 첫 단계부터 그 묶음 끝까지 새 지시를 보낸다.
	 * 정비 지시는 첫 단계가 늘 CHANGE_BIT 이므로(통신 규격 4.4) 비트 교체부터 다시 한다.</li>
	 * </ul>
	 * 새 지시를 로봇이 거절하거나 응답하지 않으면 시작할 때처럼 다시 멈춘다.
	 * 돌려받은 값이 비어 있으면 작업 상태로 구분한다: RUNNING 이면 살아 있는 지시를 이어 가거나 운영자 승인을 이어서
	 * 기다리는 것이고({@link #getServerStage}), HALTED 면 다시 멈춘 것(BOLT_CHECK_FAILED), 종료 상태면 복귀까지 끝난 것이다.
	 */
	public Optional<RobotOrder> resume(Instant now) {
		requireStatus(TaskStatus.HALTED, "재개");
		FailureCode reason = haltReason;
		transitionTo(TaskStatus.RUNNING, null, now);
		haltReason = null;
		TaskOrder latest = latestOrder();
		if (latest.isAlive()) {
			return Optional.empty();
		}
		if (reason == FailureCode.BOLT_CHECK_FAILED) {
			return Optional.of(dispatchFrom(latest.getFirstStepSeq(), now));
		}
		if (latest.getStatus() == OrderStatus.COMPLETED) {
			return Optional.ofNullable(proceedAfter(latest, now));
		}
		// 단계 상태는 지시를 보낼 때 PENDING 으로 되돌리므로, 마지막 지시 안에서 성공하지 않은 첫 단계가 멈춘 곳이다.
		// 로봇이 모든 단계를 성공으로 보고하고도 지시가 실패했으면 그 지시를 처음부터 다시 보낸다.
		TaskStep from = currentStep();
		int start = from == null || latest.getOrderType() == OrderType.MAINTENANCE
				? latest.getFirstStepSeq()
				: from.getSeq();
		return Optional.of(dispatchFrom(start, now));
	}

	/**
	 * 운영자가 작업을 종료했다. 시작 전이거나 멈춘 작업만 종료할 수 있다.
	 * 마지막 지시가 살아 있으면(로봇 일시정지) 부른 쪽이 로봇에 cancel 을 보낸다 (통신 규격 4.5).
	 * 보통은 ABORTED 로 끝나고, 복귀만 남았으면 판정대로 끝난다 ({@link #terminalOnAbort}).
	 */
	public void abort(Instant now) {
		finish(terminalOnAbort(), now);
	}

	/**
	 * 종료하면 들어갈 상태 (task-state.md 9장 9번, 2026-11-09 결정).
	 * 멈춘 작업에서 마지막으로 보낸 지시가 복귀 지시면 판정과 정비는 이미 끝났고 로봇이 돌아오는 것만 남았다.
	 * 그때 ABORTED 로 끝내면 판정이 종료 상태에 남지 않아 점검 요청(ESCALATED, FR-04)과 오경보(DISMISSED)가 목록에서
	 * 빠지고, 정비를 마친 작업(COMPLETED)은 결과 확인을 받을 수 없다. 그래서 복귀가 끝났을 때와 같은 상태로 끝낸다
	 * ({@link #terminalByVerdict}: 운영자가 정비를 거절한 작업은 판정이 풀림이어도 ESCALATED).
	 * 그 밖에는 ABORTED 다. 진행 중인 작업은 여기서 정한 상태와 상관없이 종료할 수 없다.
	 */
	private TaskStatus terminalOnAbort() {
		TaskOrder latest = latestOrder();
		boolean onlyReturnLeft = status == TaskStatus.HALTED && inspectionVerdict != null && latest != null
				&& latest.getOrderType() == OrderType.RETURN;
		return onlyReturnLeft ? terminalByVerdict() : TaskStatus.ABORTED;
	}

	/**
	 * 운영자가 중단했다 (FR-23, API 4.5). 로봇에 pause 를 보내기 전에 멈춘 것으로 먼저 기록해, 그 뒤에 오는 단계 결과로
	 * 다음 지시가 나가지 않게 한다 (task-state.md 9장 4번). 부른 쪽이 커밋한 뒤 즉시 명령 pause 를 보낸다.
	 * 로봇 응답과 상관없이 작업은 HALTED 로 둔다.
	 */
	public OperatorAction requestStop(Instant now) {
		requireStatus(TaskStatus.RUNNING, "중단");
		halt(FailureCode.STOP_REQUESTED, now);
		return addOperatorAction(OperatorAction.instant(this, OperatorActionType.STOP, now));
	}

	/**
	 * 운영자가 재개를 요청했다 (D10, API 4.6). 응답을 기다리는 재개가 있으면 받지 않는다.
	 * 마지막 지시가 살아 있으면 로봇 state 로 확인한다 (통신 규격 6.4 2차).
	 * <ul>
	 * <li>state 에 그 지시가 있고 로봇이 끝내지 않았으면(일시정지) 작업은 HALTED 로 두고, 부른 쪽이 즉시 명령 resume 을
	 * 보낸다. 로봇이 받아들이면({@link #recordActionResult}) 그때 RUNNING 이 된다 (task-state.md 9장 1번).</li>
	 * <li>로봇은 끝냈다고 알리는데 서버가 결과(ORDER_FINISHED)를 아직 받지 못했거나, 수락 전 지시가 state 에 없으면
	 * 받지 않는다 (ORDER_RESULT_PENDING). 결과 없이 다음 단계를 정하지 않는다.</li>
	 * <li>수락한 지시가 state 에 없으면(로봇 재시작 등) 그 지시를 LOST 로 끝내고 아래로 간다 (task-state.md 9장 7번).</li>
	 * <li>아니면 {@link #resume} 대로 멈춘 곳부터 다시 한다. 새 지시를 보내면 바로 RUNNING 이고, 조작 결과는 그 지시의
	 * 수락·거절·응답 없음을 따른다 ({@link #settleResumeOrders}). 보낼 지시가 없으면 보내지 않은 조작으로 남긴다.</li>
	 * </ul>
	 *
	 * @param robot 이 작업 로봇의 지금 모습. 부른 쪽이 연결되어 있고 state 를 받은 로봇인지 먼저 확인한다
	 */
	public ResumeRequest requestResume(RobotView robot, Instant now) {
		requireStatus(TaskStatus.HALTED, "재개");
		boolean resumePending = operatorActions.stream()
			.anyMatch(action -> action.getAction() == OperatorActionType.RESUME && action.isPending());
		if (resumePending) {
			throw new TaskConflictException(TaskConflictException.Reason.RESUME_PENDING,
					"작업 " + id + " 에 응답을 기다리는 재개 요청이 있다");
		}
		TaskOrder latest = latestOrder();
		if (latest.isAlive()) {
			if (robot.shows(latest.getOrderId())) {
				if (robot.orderFinished()) {
					throw new TaskConflictException(TaskConflictException.Reason.ORDER_RESULT_PENDING, "로봇은 지시 "
							+ latest.getOrderId() + " 를 " + robot.orderState() + " 로 끝냈다고 알렸지만 그 결과를 아직 다 받지 못했다");
				}
				return new ResumeRequest(
						addOperatorAction(OperatorAction.instant(this, OperatorActionType.RESUME, now)), null);
			}
			if (latest.getStatus() == OrderStatus.SENT) {
				throw new TaskConflictException(TaskConflictException.Reason.ORDER_RESULT_PENDING,
						"지시 " + latest.getOrderId() + " 의 수락을 기다리고 있다");
			}
			// 수락한 지시가 로봇에 없다 (로봇 재시작 등)
			latest.markLost(now);
		}
		RobotOrder next = resume(now).orElse(null);
		OperatorAction action = next == null ? OperatorAction.notSent(this, OperatorActionType.RESUME, now)
				: OperatorAction.resumedWith(this, next.orderId(), now);
		return new ResumeRequest(addOperatorAction(action), next);
	}

	/**
	 * 운영자가 종료했다 (API 4.7). 시작 전이거나 멈춘 작업만 종료할 수 있다.
	 * 마지막 지시가 살아 있으면(로봇 일시정지) 부른 쪽이 커밋한 뒤 즉시 명령 cancel 을 보낸다. 로봇 응답과 상관없이 바로 끝난다.
	 * 종료 상태는 ABORTED 이고, 복귀 지시만 남았으면 판정대로다 ({@link #terminalOnAbort}, task-state.md 9장 9번).
	 * 서버는 복귀 지시를 보내지 않는다. 로봇이 새 지시를 받을 수 있는 모드로 돌아가는 방법은 RS 가 정한다
	 * (2026-11-03 결정, task-state.md 9장 8번, 통신 규격 D-16).
	 *
	 * @param robot 이 작업 로봇의 지금 모습. 믿을 수 있으면 로봇이 이미 끝냈거나 잃은 지시에는 cancel 을 보내지 않는다
	 */
	public OperatorAction requestAbort(RobotView robot, Instant now) {
		TaskOrder latest = latestOrder();
		abort(now);
		boolean cancel = cancelNeeded(latest, robot);
		if (latest != null && lostByRobot(latest, robot)) {
			latest.markLost(now);
		}
		return addOperatorAction(cancel ? OperatorAction.instant(this, OperatorActionType.ABORT, now)
				: OperatorAction.notSent(this, OperatorActionType.ABORT, now));
	}

	/**
	 * 종료할 때 로봇에 cancel 을 보낼지 (통신 규격 6.4). 로봇이 끊겨 있거나 state 를 모르면 서버 기록대로 정한다.
	 * 수락 전(SENT) 지시는 state 에 없어도 곧 수락될 수 있어 보낸다.
	 */
	private static boolean cancelNeeded(TaskOrder latest, RobotView robot) {
		if (latest == null || !latest.isAlive()) {
			return false;
		}
		if (!robot.reliable()) {
			return true;
		}
		if (robot.shows(latest.getOrderId())) {
			return !robot.orderFinished();
		}
		return latest.getStatus() == OrderStatus.SENT;
	}

	/** 수락한 지시가 믿을 수 있는 로봇 state 에 없다 (로봇 재시작 등). LOST 로 끝낼 지시다 */
	private static boolean lostByRobot(TaskOrder order, RobotView robot) {
		return order.getStatus() == OrderStatus.ACCEPTED && robot.reliable() && !robot.shows(order.getOrderId());
	}

	/**
	 * 멈춘 작업인데 로봇이 이 작업의 지시를 실행하고 있다 (통신 규격 6.4, task-state.md 9장 6번, 2026-11-03 결정).
	 * 응답 없음으로 정리한 지시나 resume 이 늦게 실행됐거나, 끊겨서 pause 가 닿지 않았던 로봇이 다시 붙은 경우다.
	 * 서버가 pause 를 보내 멈추고 작업은 HALTED 그대로 둔다. 운영자가 다시 재개한다.
	 * 재개 결과를 기다리는 중이면(로봇이 resume 을 받아 움직이는 것이 맞다), 결과를 기다리는 pause 가 이미 있으면 보내지 않는다.
	 * 실행 중이던 시도는 로봇이 pause 를 받아들였을 때 닫는다 ({@link #recordActionResult}). 거부하면 로봇이 계속 움직이므로 열어 둔다.
	 *
	 * @param orderId 로봇 state 에 ACCEPTED·RUNNING 으로 보이는 지시
	 * @return 부른 쪽이 커밋한 뒤 즉시 명령 pause 로 보낼 조작. 보내지 않으면 empty
	 */
	public Optional<OperatorAction> requestHaltedOrderPause(String orderId, Instant now) {
		if (status != TaskStatus.HALTED || findOrder(orderId) == null) {
			return Optional.empty();
		}
		boolean waiting = operatorActions.stream()
			.anyMatch(action -> action.isPending() && (action.getAction() == OperatorActionType.RESUME
					|| action.getAction() == OperatorActionType.STOP));
		if (waiting) {
			return Optional.empty();
		}
		return Optional.of(addOperatorAction(OperatorAction.serverPause(this, now)));
	}

	/**
	 * 로봇이 즉시 명령을 처리했다 (state 의 actionStates, 통신 규격 4.5).
	 * 기다리던 재개를 로봇이 받아들였고 작업이 아직 멈춰 있으면 {@link #resume} 으로 RUNNING 이 된다.
	 * 기다리는 사이 그 지시가 성공으로 끝났으면 이어서 판단하므로 보낼 지시를 돌려줄 수 있다. 실패·취소 등으로 끝났으면
	 * (event 가 state 보다 먼저 처리됨) 멈춘 채로 두고 운영자가 다시 재개한다. 실패 뒤 다음 지시는 사람이 재개해야 나간다 (FR-08).
	 * 응답 없음으로 정리한 뒤 늦게 온 결과는 기록만 고친다. 그 resume 으로 로봇이 움직이면 {@link #requestHaltedOrderPause} 로 멈춘다.
	 * 멈춘 작업에 보낸 pause 를 로봇이 받아들였으면(늦게 왔어도) 아직 열린 시도를 닫는다 ({@link #stopOpenAttempts}).
	 *
	 * @param accepted 로봇이 FINISHED 로 알렸으면 true, FAILED 면 false
	 * @param reason   FAILED 이유. FINISHED 면 무시한다
	 */
	public EventHandling recordActionResult(long operatorActionId, boolean accepted, String reason, Instant now) {
		OperatorAction action = findOperatorAction(operatorActionId);
		if (action == null || action.getOrderId() != null) {
			return EventHandling.ignored();
		}
		boolean awaited = action.isPending();
		if (!action.respond(accepted, reason, now)) {
			return EventHandling.ignored();
		}
		if (awaited && accepted && action.getAction() == OperatorActionType.RESUME && status == TaskStatus.HALTED
				&& latestOrderAliveOrCompleted()) {
			return EventHandling.applied(resume(now).orElse(null));
		}
		if (accepted && action.getAction() == OperatorActionType.STOP && status == TaskStatus.HALTED
				&& stopOpenAttempts(now)) {
			// 단계 상태가 바뀌었으니 관제에 알린다. 보낼 지시는 없다
			return EventHandling.applied(null);
		}
		return EventHandling.recordedOnly();
	}

	/**
	 * 로봇이 pause 를 받아들여 멈췄다. 살아 있는 지시에서 아직 열린 시도에 작업이 멈춘 이유와 지금 시각을 남긴다.
	 * 서버가 보낸 pause({@link #requestHaltedOrderPause})는 시도를 연 채로 보낸다. 운영자 중단은 실행 중이던 시도를 바로 닫지만
	 * ({@link #halt}), pause 가 닿기 전에 로봇이 다음 단계를 시작했으면 그 시도가 열려 있다. 닫아 두지 않으면 재개 뒤 로봇이 그 단계를
	 * 다시 시작할 때 STEP_STARTED 가 중복으로 버려져 두 번 실행한 것이 한 시도로 합쳐진다 (task-state.md 6장).
	 *
	 * @return 닫은 시도가 있으면 true
	 */
	private boolean stopOpenAttempts(Instant now) {
		boolean stopped = false;
		for (TaskOrder order : orders) {
			if (!order.isAlive()) {
				continue;
			}
			for (TaskStep step : stepsIn(order)) {
				stopped |= step.stopOpenAttempt(order, haltReason, now, isLatestFor(order, step));
			}
		}
		return stopped;
	}

	/** 즉시 명령을 보낸 지 정한 시간 안에 결과가 없었다 (통신 규격 6.1). 작업 상태는 바꾸지 않는다 */
	public EventHandling markActionNoAck(long operatorActionId, Instant now) {
		OperatorAction action = findOperatorAction(operatorActionId);
		if (action == null || !action.awaitsInstantAction() || !action.markNoAck(now)) {
			return EventHandling.ignored();
		}
		return EventHandling.recordedOnly();
	}

	/**
	 * 새 지시로 재개한 조작의 결과를 그 지시의 수락·거절·응답 없음에 맞춘다. 로봇 보고를 반영할 때마다 부른다.
	 *
	 * @return 결과가 바뀐 조작
	 */
	List<OperatorAction> settleResumeOrders(Instant now) {
		List<OperatorAction> changed = new ArrayList<>();
		for (OperatorAction action : operatorActions) {
			TaskOrder order = action.getOrderId() == null ? null : findOrder(action.getOrderId());
			if (order != null && action.followOrder(order, now)) {
				changed.add(action);
			}
		}
		return changed;
	}

	/** 운영자 조작. 없으면 null */
	OperatorAction findOperatorAction(long operatorActionId) {
		return operatorActions.stream()
			.filter(action -> action.getId() != null && action.getId() == operatorActionId)
			.findFirst()
			.orElse(null);
	}

	/** 즉시 명령 resume 으로 이어 갈 수 있는지: 마지막 지시가 살아 있거나 성공으로 끝났다 */
	private boolean latestOrderAliveOrCompleted() {
		TaskOrder latest = latestOrder();
		return latest != null && (latest.isAlive() || latest.getStatus() == OrderStatus.COMPLETED);
	}

	private OperatorAction addOperatorAction(OperatorAction action) {
		operatorActions.add(action);
		return action;
	}

	/**
	 * 재개 요청을 기록한 결과.
	 *
	 * @param order 멈춘 곳부터 다시 하려고 보낼 새 지시. 즉시 명령 resume 을 보내거나 보낼 것이 없으면 null
	 */
	public record ResumeRequest(OperatorAction action, RobotOrder order) {

	}

	/**
	 * 사람이 작업 결과를 확인했다 (FR-19, API 4.8). COMPLETED 작업에 한 번만 남긴다. 작업 상태는 바꾸지 않는다.
	 *
	 * @param note 메모. 비어 있으면 남기지 않는다. 길이는 API 가 {@link TaskReview#NOTE_MAX_LENGTH} 로 막는다
	 * @param by   확인한 운영자
	 */
	public void review(boolean passed, String note, AppUser by, Instant now) {
		requireStatus(TaskStatus.COMPLETED, "결과 확인");
		if (review != null) {
			throw new TaskAlreadyRecordedException(TaskAlreadyRecordedException.Reason.ALREADY_REVIEWED,
					"작업 " + id + " 은 이미 결과를 확인했다");
		}
		review = new TaskReview(passed, blankToNull(note), by, now);
	}

	/**
	 * 점검 요청을 처리했다 (FR-04, API 5.2). ESCALATED 작업에 한 번만 남긴다. 작업 상태는 바꾸지 않는다.
	 *
	 * @param note 처리 내용. 비어 있으면 남기지 않는다. 길이는 API 가 {@link InspectionResolution#NOTE_MAX_LENGTH} 로 막는다
	 * @param by   처리한 운영자
	 */
	public void resolveInspection(String note, AppUser by, Instant now) {
		requireStatus(TaskStatus.ESCALATED, "점검 요청 처리");
		if (inspectionResolution != null) {
			throw new TaskAlreadyRecordedException(TaskAlreadyRecordedException.Reason.ALREADY_RESOLVED,
					"작업 " + id + " 의 점검 요청은 이미 처리했다");
		}
		inspectionResolution = new InspectionResolution(blankToNull(note), by, now);
	}

	/**
	 * 운영자가 정비를 승인하거나 거절했다 (아키텍처 개정 E 3-3, API 4.13). 승인을 기다리는 진행 중인
	 * 작업에 한 번만 남긴다. 멈춘 작업은 재개한 뒤에 받는다.
	 * <ul>
	 * <li>승인: 정비·복귀 단계를 붙이고 첫 정비 지시를 돌려준다.</li>
	 * <li>거절: 정비 없이 복귀 단계만 붙이고 복귀 지시를 돌려준다. 복귀가 끝나면 ESCALATED 다 ({@link #terminalByVerdict}).</li>
	 * </ul>
	 * 지시를 로봇이 거절하거나 응답하지 않으면 다른 지시처럼 멈춘다.
	 *
	 * @param note 메모. 비어 있으면 남기지 않는다. 길이는 API 가 {@link TaskApproval#NOTE_MAX_LENGTH} 로 막는다
	 * @param by   승인·거절한 운영자
	 * @return 로봇에 보낼 지시. 부른 쪽이 커밋한 뒤 보낸다
	 */
	public RobotOrder decideApproval(boolean approved, String note, AppUser by, Instant now) {
		if (status != TaskStatus.RUNNING || serverStage != ServerStage.APPROVAL) {
			throw new InvalidTaskTransitionException(id, status, approved ? "정비 승인" : "정비 거절");
		}
		approval = new TaskApproval(approved, blankToNull(note), by, now);
		leaveServerStage();
		int next = steps.size() + 1;
		planAfterInspection(approved);
		return dispatchFrom(next, now);
	}

	/**
	 * 진행 중인 단계: 마지막으로 보낸 지시에서 아직 성공하지 않은 첫 단계. 시작 전이면 첫 단계이고,
	 * 그 지시의 단계가 모두 성공했으면 null 이다. 지난 지시에서 보고가 빠진 단계를 가리키지 않게 마지막 지시 안에서만 찾는다.
	 */
	TaskStep currentStep() {
		TaskOrder latest = latestOrder();
		List<TaskStep> scope = latest == null ? steps : stepsIn(latest);
		return scope.stream()
				.filter(step -> step.getStatus() != StepStatus.SUCCEEDED)
				.findFirst()
				.orElse(null);
	}

	/** 지시가 성공한 뒤의 다음 판단. 이어서 보낼 지시가 없으면 null */
	private RobotOrder proceedAfter(TaskOrder order, Instant now) {
		switch (order.getOrderType()) {
			case INSPECTION -> {
				if (inspectionVerdict == null) {
					inspectionVerdict = judge();
					boolean loose = inspectionVerdict == InspectionVerdict.LOOSE;
					if (loose && approvalRequired) {
						// 정비 지시를 보내기 전에 운영자 승인을 기다린다. 단계는 승인·거절 뒤에 붙인다 (decideApproval)
						serverStage = ServerStage.APPROVAL;
						serverStageStartedAt = now;
						return null;
					}
					planAfterInspection(loose);
				}
				else if (serverStage == ServerStage.APPROVAL) {
					// 승인을 기다리다 멈춘 작업을 재개했다. 이어서 기다린다
					return null;
				}
				// 사전 검증(FR-24)은 아직 없다 (task-state.md 7장)
			}
			case MAINTENANCE -> {
				if (!recheckPassed(order)) {
					enterHalted(FailureCode.BOLT_CHECK_FAILED, now);
					return null;
				}
				// 비트가 남았으면 다음 정비 지시다. 마지막이면 기준선 복귀 확인 뒤 복귀 지시인데,
				// 판정 기준(통신 규격 D-4)이 없어 확인을 건너뛰고 바로 복귀 지시를 보낸다 (task-state.md 7.3)
				if (step(order.getLastStepSeq() + 1).getOrderType() == OrderType.RETURN) {
					log.info("작업 {}: 기준선 확인 생략 (판정 기준 D-4 전). 마지막 정비 지시 {} 뒤 바로 복귀 지시를 보낸다", id,
							order.getOrderId());
				}
			}
			case RETURN -> {
				// 종료 상태는 복귀가 끝난 뒤에 들어간다. 돌아오는 동안 다음 작업이 시작되지 않게 한다 (task-state.md 3장)
				finish(terminalByVerdict(), now);
				return null;
			}
		}
		return dispatchFrom(order.getLastStepSeq() + 1, now);
	}

	/**
	 * 복귀가 끝났을 때의 종료 상태. 판정대로인데, 운영자가 정비를 거절했으면 판정이 풀림이어도 정비하지 않았으므로
	 * 사람이 보게 넘긴다 (ESCALATED, 점검 요청 FR-04).
	 */
	private TaskStatus terminalByVerdict() {
		return approval != null && !approval.isApproved() ? TaskStatus.ESCALATED : inspectionVerdict.terminal();
	}

	private void leaveServerStage() {
		serverStage = null;
		serverStageStartedAt = null;
	}

	/** 판정 (개정 E 판단2, task-state.md 4장). 위에서부터 처음 맞는 규칙을 쓴다. */
	private InspectionVerdict judge() {
		boolean cannotBuildOrder = bolts.isEmpty() || bolts.stream().anyMatch(bolt -> !bolt.isRegistered()
				|| bolt.getRobotVerdict() == null
				|| (bolt.getRobotVerdict() == RobotVerdict.LOOSE_SUSPECTED && bolt.getBitId() == null));
		if (cannotBuildOrder) {
			return InspectionVerdict.UNDETERMINED;
		}
		if (bolts.stream().anyMatch(bolt -> bolt.getRobotVerdict() == RobotVerdict.LOOSE_SUSPECTED)) {
			return InspectionVerdict.LOOSE;
		}
		if (bolts.stream().allMatch(bolt -> bolt.getRobotVerdict() == RobotVerdict.OK)) {
			return InspectionVerdict.NO_ISSUE;
		}
		return InspectionVerdict.UNDETERMINED;
	}

	/**
	 * 판정 뒤 단계를 붙인다. 풀린 볼트는 비트마다 정비 지시 1건이고, 마지막은 늘 복귀 지시다 (FR-06).
	 *
	 * @param maintain 정비할지. 판정이 풀림이고, 승인을 거치는 작업이면 운영자가 승인했을 때다
	 */
	private void planAfterInspection(boolean maintain) {
		if (maintain) {
			Map<String, List<String>> looseByBit = new LinkedHashMap<>();
			bolts.stream()
					.filter(bolt -> bolt.getRobotVerdict() == RobotVerdict.LOOSE_SUSPECTED)
					.forEach(bolt -> looseByBit.computeIfAbsent(bolt.getBitId(), bit -> new ArrayList<>())
							.add(bolt.getBoltId()));
			looseByBit.forEach((bitId, boltIds) -> {
				addStep(StepType.CHANGE_BIT, OrderType.MAINTENANCE, params("bitId", bitId));
				// 점검 뒤 이미 도킹해 있으면 로봇이 바로 성공으로 처리한다 (통신 규격 5.1)
				addStep(StepType.NAVIGATE, OrderType.MAINTENANCE, params("target", dockTarget()));
				addStep(StepType.DOCK, OrderType.MAINTENANCE, params("equipmentId", equipmentId));
				addStep(StepType.FASTEN, OrderType.MAINTENANCE, params("boltIds", boltIds, "bitId", bitId));
				addStep(StepType.CHECK_BOLT, OrderType.MAINTENANCE, params("boltIds", boltIds, "method", TORQUE_MARK));
			});
		}
		addStep(StepType.UNDOCK, OrderType.RETURN, params());
		addStep(StepType.NAVIGATE, OrderType.RETURN, params("target", HOME));
	}

	/** 정비 지시에서 확인한 볼트가 모두 OK 인지 */
	private boolean recheckPassed(TaskOrder order) {
		return boltsIn(order, StepType.CHECK_BOLT).stream().allMatch(boltId -> {
			TaskBolt bolt = findBolt(boltId);
			return bolt != null && bolt.getRecheckVerdict() == RobotVerdict.OK;
		});
	}

	/** firstSeq 단계부터 그 지시 묶음의 끝까지 지시를 만들고, 보낸 것으로 남긴다 */
	private RobotOrder dispatchFrom(int firstSeq, Instant now) {
		TaskStep first = step(firstSeq);
		OrderType type = first.getOrderType();
		TaskOrder order = new TaskOrder(this, "ord-" + id + "-" + (orders.size() + 1), type, firstSeq,
				groupEnd(firstSeq), now);
		orders.add(order);
		List<TaskStep> sent = stepsIn(order);
		// 다시 보내는 단계도 이 지시의 진행을 새로 따른다. 지난 지시의 성공이 재개 지점을 건너뛰게 하지 않는다
		sent.forEach(TaskStep::resetForDispatch);
		if (type == OrderType.MAINTENANCE) {
			// 다시 보내는 정비 지시면 지난 확인 결과로 판단하지 않도록 지운다
			boltsIn(order, StepType.CHECK_BOLT).forEach(boltId -> {
				TaskBolt bolt = findBolt(boltId);
				if (bolt != null) {
					bolt.clearRecheck();
				}
			});
		}
		List<RobotOrder.Step> robotSteps = IntStream.range(0, sent.size())
				.mapToObj(i -> new RobotOrder.Step(i + 1, sent.get(i).getStep(), sent.get(i).getParams()))
				.toList();
		String bitId = type == OrderType.MAINTENANCE ? (String) first.getParams().get("bitId") : null;
		String target = type == OrderType.RETURN ? null : equipmentId;
		return new RobotOrder(order.getOrderId(), "wo-" + id, type, target, bitId, robotSteps);
	}

	/** seq 단계가 든 지시 묶음의 마지막 단계. 묶음은 같은 지시 종류의 연속이고, 정비는 CHANGE_BIT 마다 새 묶음이다 */
	private int groupEnd(int seq) {
		OrderType type = step(seq).getOrderType();
		int last = seq;
		while (last < steps.size()) {
			TaskStep next = step(last + 1);
			if (next.getOrderType() != type || next.getStep() == StepType.CHANGE_BIT) {
				break;
			}
			last++;
		}
		return last;
	}

	/** 그 지시에서 type 단계가 다루는 볼트 */
	private List<String> boltsIn(TaskOrder order, StepType type) {
		return stepsIn(order).stream()
				.filter(step -> step.getStep() == type)
				.flatMap(step -> step.boltIds().stream())
				.toList();
	}

	/** seq 단계를 담아 마지막으로 보낸 지시. 아직 보내지 않았으면 null */
	private TaskOrder latestOrderFor(int seq) {
		for (int i = orders.size() - 1; i >= 0; i--) {
			TaskOrder order = orders.get(i);
			if (order.getFirstStepSeq() <= seq && seq <= order.getLastStepSeq()) {
				return order;
			}
		}
		return null;
	}

	/** 이 지시가 그 단계를 마지막으로 보낸 지시인지. 아니면 그 단계의 보고는 시도 기록만 남긴다 */
	private boolean isLatestFor(TaskOrder order, TaskStep step) {
		return order == latestOrderFor(step.getSeq());
	}

	/** 이 지시가 그 지시 묶음을 마지막으로 보낸 지시인지. 다시 보낸 정비 지시가 있으면 지난 것의 볼트 보고는 받지 않는다 */
	private boolean isLatestGroupOrder(TaskOrder order) {
		return order == latestOrderFor(order.getFirstStepSeq());
	}

	private TaskStep step(int seq) {
		return steps.get(seq - 1);
	}

	private List<TaskStep> stepsIn(TaskOrder order) {
		return steps.subList(order.getFirstStepSeq() - 1, order.getLastStepSeq());
	}

	private TaskStep stepIn(TaskOrder order, int orderStepSeq) {
		int seq = order.taskStepSeq(orderStepSeq);
		return seq < 0 ? null : step(seq);
	}

	private TaskOrder findOrder(String orderId) {
		return orders.stream().filter(order -> order.getOrderId().equals(orderId)).findFirst().orElse(null);
	}

	private TaskBolt findBolt(String boltId) {
		return bolts.stream().filter(bolt -> bolt.getBoltId().equals(boltId)).findFirst().orElse(null);
	}

	private TaskOrder latestOrder() {
		return orders.isEmpty() ? null : orders.get(orders.size() - 1);
	}

	/** 작업이 진행 중이고 이 지시가 마지막으로 보낸 지시인지. 아니면 보고를 기록만 한다 */
	private boolean isCurrent(TaskOrder order) {
		return status == TaskStatus.RUNNING && order == latestOrder();
	}

	private String dockTarget() {
		return equipmentId + ".dock";
	}

	private void addStep(StepType type, OrderType orderType, Map<String, Object> params) {
		steps.add(new TaskStep(this, steps.size() + 1, type, orderType, params));
	}

	/** 키와 값을 번갈아 받아 순서를 지키는 params 를 만든다 */
	private static Map<String, Object> params(Object... keysAndValues) {
		Map<String, Object> params = new LinkedHashMap<>();
		for (int i = 0; i < keysAndValues.length; i += 2) {
			params.put((String) keysAndValues[i], keysAndValues[i + 1]);
		}
		return params;
	}

	private void enterHalted(FailureCode reason, Instant now) {
		transitionTo(TaskStatus.HALTED, reason, now);
		haltReason = reason;
	}

	private void finish(TaskStatus terminal, Instant now) {
		transitionTo(terminal, null, now);
		finishedAt = now;
		// 승인을 기다리다 종료한 작업이다 (운영자 종료). 끝난 작업에는 서버 단계가 없다
		leaveServerStage();
	}

	private static String blankToNull(String text) {
		return text == null || text.isBlank() ? null : text.strip();
	}

	private void requireStatus(TaskStatus expected, String operation) {
		if (status != expected) {
			throw new InvalidTaskTransitionException(id, status, operation);
		}
	}

	private void transitionTo(TaskStatus next, FailureCode reason, Instant now) {
		if (!status.canTransitionTo(next)) {
			throw new InvalidTaskTransitionException(id, status, next + "(으)로 전이");
		}
		statusChanges.add(new TaskStatusChange(this, now, status, next, reason));
		status = next;
	}

	public Long getId() {
		return id;
	}

	public String getRobotId() {
		return robotId;
	}

	public String getEquipmentId() {
		return equipmentId;
	}

	public Long getAnomalyEventId() {
		return anomalyEventId;
	}

	public TaskStatus getStatus() {
		return status;
	}

	public InspectionVerdict getInspectionVerdict() {
		return inspectionVerdict;
	}

	public FailureCode getHaltReason() {
		return haltReason;
	}

	public Instant getCreatedAt() {
		return createdAt;
	}

	public Instant getStartedAt() {
		return startedAt;
	}

	public Instant getFinishedAt() {
		return finishedAt;
	}

	/** 사람 결과 확인. 확인 전이거나 COMPLETED 가 아니면 null */
	public TaskReview getReview() {
		return review;
	}

	/** 점검 요청 처리. 처리 전이거나 ESCALATED 가 아니면 null */
	public InspectionResolution getInspectionResolution() {
		return inspectionResolution;
	}

	/** 판정이 풀림이면 정비 지시 전에 운영자 승인을 거치는 작업인지 */
	public boolean isApprovalRequired() {
		return approvalRequired;
	}

	/** 진행 중인 서버 단계. 없으면 null. 작업이 멈춰 있어도(HALTED) 재개하면 이어 갈 단계가 남아 있다 */
	public ServerStage getServerStage() {
		return serverStage;
	}

	public Instant getServerStageStartedAt() {
		return serverStageStartedAt;
	}

	/** 운영자의 정비 승인·거절. 승인을 거치지 않는 작업이거나 아직 정하지 않았으면 null */
	public TaskApproval getApproval() {
		return approval;
	}

	public List<TaskStep> getSteps() {
		return Collections.unmodifiableList(steps);
	}

	public List<TaskOrder> getOrders() {
		return Collections.unmodifiableList(orders);
	}

	/** 마지막으로 보낸 지시. 시작 전에는 empty. 종료할 때 cancel 을 보낼지 정하는 데 쓴다 */
	public Optional<TaskOrder> getLatestOrder() {
		return Optional.ofNullable(latestOrder());
	}

	public List<TaskBolt> getBolts() {
		return Collections.unmodifiableList(bolts);
	}

	/** 상태가 바뀐 기록 (API 4.4 타임라인). 시간순이다 */
	public List<TaskStatusChange> getStatusChanges() {
		return Collections.unmodifiableList(statusChanges);
	}

	/** 운영자 조작 (API 4.4 타임라인). 요청한 순서다 */
	public List<OperatorAction> getOperatorActions() {
		return Collections.unmodifiableList(operatorActions);
	}

	/**
	 * 로봇은 마지막 지시를 끝냈다고 알렸는데 끝 보고(ORDER_FINISHED)가 정한 시간 안에 오지 않았는지 (API 4.2·4.3
	 * order_result_overdue, 통신 규격 6.4). 끝 보고가 오거나, 그 지시를 끝내거나(LOST), 작업이 끝나면 false 다
	 */
	public boolean isOrderResultOverdue() {
		TaskOrder latest = latestOrder();
		return TaskStatus.IN_PROGRESS.contains(status) && latest != null && latest.isResultOverdue();
	}

	/** 진행 중인 단계 (API 4.3 current_step). 아직 성공하지 않은 첫 단계이고, 모두 성공했으면 null */
	public StepType getCurrentStepType() {
		TaskStep step = currentStep();
		return step == null ? null : step.getStep();
	}

}

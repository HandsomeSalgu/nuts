package com.a201.backend.task;

import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import jakarta.persistence.CascadeType;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.OneToMany;
import jakarta.persistence.OrderBy;
import jakarta.persistence.Table;

/** 작업의 단계 하나. 어느 지시에 들어가는지와 로봇에 보낼 params 를 갖고, 상태는 가장 최근 시도를 따른다. */
@Entity
@Table(name = "task_step")
public class TaskStep {

	@Id
	@GeneratedValue(strategy = GenerationType.IDENTITY)
	private Long id;

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumn(name = "task_id")
	private Task task;

	@Column(nullable = false)
	private int seq;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private StepType step;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private OrderType orderType;

	/** 로봇에 보낼 params 그대로 (통신 규격 5.2). 키는 camelCase 다 */
	@JdbcTypeCode(SqlTypes.JSON)
	@Column(nullable = false)
	private Map<String, Object> params;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private StepStatus status;

	/** 로봇이 이 단계를 시작한 횟수. 시작 전에는 0 */
	@Column(nullable = false)
	private int attempt;

	@OneToMany(mappedBy = "taskStep", cascade = CascadeType.ALL, orphanRemoval = true)
	@OrderBy("attempt")
	private List<TaskStepAttempt> attempts = new ArrayList<>();

	protected TaskStep() {
	}

	TaskStep(Task task, int seq, StepType step, OrderType orderType, Map<String, Object> params) {
		this.task = task;
		this.seq = seq;
		this.step = step;
		this.orderType = orderType;
		this.params = params;
		this.status = StepStatus.PENDING;
	}

	/** 이 단계를 담은 지시를 보냈다. 단계 상태는 마지막으로 보낸 지시의 진행을 나타내므로 다시 PENDING 이다 */
	void resetForDispatch() {
		status = StepStatus.PENDING;
	}

	/**
	 * 로봇이 이 단계를 시작했다 (STEP_STARTED). 일시정지 뒤 다시 시작하면 새 시도로 남긴다.
	 * 같은 지시의 시도가 아직 열려 있으면(결과도 멈춘 기록도 없음) 중복 보고라 false
	 *
	 * @param updatesStatus 이 단계를 마지막으로 보낸 지시의 보고인지. 지난 지시의 보고면 시도만 남기고 상태는 그대로 둔다
	 */
	boolean start(TaskOrder order, Instant startedAt, boolean updatesStatus) {
		TaskStepAttempt latest = latestAttemptOf(order);
		if (latest != null && latest.isOpen()) {
			return false;
		}
		openAttempt(order, startedAt);
		if (updatesStatus) {
			status = StepStatus.RUNNING;
		}
		return true;
	}

	/**
	 * 로봇이 보고한 결과를 이 지시의 마지막 시도에 남긴다. 시작 보고를 놓쳤으면 시도를 새로 연다.
	 * 이미 결과가 있는 시도면 중복 보고라 false
	 *
	 * @param updatesStatus 이 단계를 마지막으로 보낸 지시의 보고인지. 지난 지시의 보고면 시도만 남기고 상태는 그대로 둔다
	 */
	boolean finish(TaskOrder order, StepReport report, Instant now, boolean updatesStatus) {
		TaskStepAttempt latest = latestAttemptOf(order);
		if (latest != null && latest.isReported()) {
			return false;
		}
		if (latest == null) {
			latest = openAttempt(order, report.startedAt());
		}
		latest.record(report, now);
		if (updatesStatus) {
			status = report.result() == StepOutcome.SUCCEEDED ? StepStatus.SUCCEEDED : StepStatus.FAILED;
		}
		return true;
	}

	private TaskStepAttempt openAttempt(TaskOrder order, Instant startedAt) {
		attempt++;
		TaskStepAttempt opened = new TaskStepAttempt(this, attempt, order, startedAt);
		attempts.add(opened);
		return opened;
	}

	/** 그 지시로 실행한 마지막 시도. 없으면 null */
	private TaskStepAttempt latestAttemptOf(TaskOrder order) {
		for (int i = attempts.size() - 1; i >= 0; i--) {
			// 시도의 지시가 지연 로딩 프록시일 수 있어 인스턴스가 아니라 지시 ID 로 비교한다
			if (attempts.get(i).getOrderId().equals(order.getOrderId())) {
				return attempts.get(i);
			}
		}
		return null;
	}

	/** 로봇의 결과 보고 없이 작업이 멈췄다 (중단 요청 등). 진행 중인 시도에 이유를 남긴다 */
	void stop(FailureCode reason, Instant now) {
		TaskStepAttempt latest = latestAttempt();
		if (status != StepStatus.RUNNING || latest == null || latest.isReported()) {
			return;
		}
		status = StepStatus.STOPPED;
		latest.markHalted(reason, now);
	}

	/**
	 * 로봇이 pause 를 받아들여 이 지시로 실행 중이던 시도가 멈췄다. 아직 열린 시도에 멈춘 이유와 시각을 남겨, 재개 뒤 로봇이 이 단계를
	 * 다시 시작하면 새 시도가 되게 한다 (task-state.md 6장)
	 *
	 * @param updatesStatus 이 단계를 마지막으로 보낸 지시인지. 그렇고 실행 중이었으면 단계 상태를 STOPPED 로 둔다
	 * @return 닫은 시도가 있으면 true
	 */
	boolean stopOpenAttempt(TaskOrder order, FailureCode reason, Instant now, boolean updatesStatus) {
		TaskStepAttempt latest = latestAttemptOf(order);
		if (latest == null || !latest.isOpen()) {
			return false;
		}
		latest.markHalted(reason, now);
		if (updatesStatus && status == StepStatus.RUNNING) {
			status = StepStatus.STOPPED;
		}
		return true;
	}

	TaskStepAttempt latestAttempt() {
		return attempts.isEmpty() ? null : attempts.get(attempts.size() - 1);
	}

	/** params 의 boltIds. 없으면 빈 목록 */
	List<String> boltIds() {
		Object value = params.get("boltIds");
		if (!(value instanceof List<?> list)) {
			return List.of();
		}
		return list.stream().map(String::valueOf).toList();
	}

	public Long getId() {
		return id;
	}

	public int getSeq() {
		return seq;
	}

	public StepType getStep() {
		return step;
	}

	public OrderType getOrderType() {
		return orderType;
	}

	public Map<String, Object> getParams() {
		return Collections.unmodifiableMap(params);
	}

	public StepStatus getStatus() {
		return status;
	}

	public int getAttempt() {
		return attempt;
	}

	public List<TaskStepAttempt> getAttempts() {
		return Collections.unmodifiableList(attempts);
	}

}

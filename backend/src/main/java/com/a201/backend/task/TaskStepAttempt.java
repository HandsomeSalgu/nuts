package com.a201.backend.task;

import java.time.Instant;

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
import jakarta.persistence.Table;

/** 로봇이 단계를 한 번 실행한 기록과 그 결과 (FR-07, FR-20). 로봇이 단계를 시작할 때(STEP_STARTED) 생긴다. */
@Entity
@Table(name = "task_step_attempt")
public class TaskStepAttempt {

	static final int DETAIL_MAX_LENGTH = 500;

	/** task_bolt.bit_id 도 같은 길이다. 칼럼 길이와 맞는지는 TaskSchemaTests 가 확인한다 */
	static final int BIT_ID_MAX_LENGTH = 20;

	@Id
	@GeneratedValue(strategy = GenerationType.IDENTITY)
	private Long id;

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumn(name = "task_step_id")
	private TaskStep taskStep;

	/** 이 시도가 들어 있던 지시 */
	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumn(name = "task_order_id")
	private TaskOrder taskOrder;

	@Column(nullable = false)
	private int attempt;

	@Enumerated(EnumType.STRING)
	private StepOutcome outcome;

	private Integer retries;

	@Enumerated(EnumType.STRING)
	private FailureCode failureCode;

	private String detail;

	/** 로봇이 보고한 사용 비트 (FR-20) */
	private String bitId;

	/** 로봇의 결과 보고 없이 서버가 작업을 멈춘 이유 (중단 요청 등). 재개해도 남는다 */
	@Enumerated(EnumType.STRING)
	private FailureCode haltReason;

	/** 로봇이 보고한 단계 시작·종료 시각 (FR-07) */
	private Instant startedAt;

	private Instant finishedAt;

	/** 서버가 로봇의 결과를 받은 시각 */
	private Instant receivedAt;

	/** 서버가 결과 보고 없이 멈춘 것으로 기록한 시각 */
	private Instant haltedAt;

	protected TaskStepAttempt() {
	}

	TaskStepAttempt(TaskStep taskStep, int attempt, TaskOrder taskOrder, Instant startedAt) {
		this.taskStep = taskStep;
		this.attempt = attempt;
		this.taskOrder = taskOrder;
		this.startedAt = startedAt;
	}

	/** 로봇이 이 시도의 결과를 보고했는지 */
	boolean isReported() {
		return outcome != null;
	}

	/** 결과도, 서버가 멈춘 기록도 없이 진행 중인 시도인지 */
	boolean isOpen() {
		return outcome == null && haltedAt == null;
	}

	void markHalted(FailureCode reason, Instant now) {
		haltReason = reason;
		haltedAt = now;
	}

	void record(StepReport report, Instant now) {
		outcome = report.result();
		retries = report.retries();
		failureCode = report.failureCode();
		detail = Texts.truncate(report.detail(), DETAIL_MAX_LENGTH);
		bitId = Texts.truncate(report.bitId(), BIT_ID_MAX_LENGTH);
		if (report.startedAt() != null) {
			startedAt = report.startedAt();
		}
		finishedAt = report.finishedAt();
		receivedAt = now;
	}

	public Long getId() {
		return id;
	}

	public int getAttempt() {
		return attempt;
	}

	TaskOrder getTaskOrder() {
		return taskOrder;
	}

	public String getOrderId() {
		return taskOrder.getOrderId();
	}

	public StepOutcome getOutcome() {
		return outcome;
	}

	public Integer getRetries() {
		return retries;
	}

	public FailureCode getFailureCode() {
		return failureCode;
	}

	public String getDetail() {
		return detail;
	}

	public String getBitId() {
		return bitId;
	}

	public FailureCode getHaltReason() {
		return haltReason;
	}

	public Instant getStartedAt() {
		return startedAt;
	}

	public Instant getFinishedAt() {
		return finishedAt;
	}

	public Instant getReceivedAt() {
		return receivedAt;
	}

	public Instant getHaltedAt() {
		return haltedAt;
	}

}

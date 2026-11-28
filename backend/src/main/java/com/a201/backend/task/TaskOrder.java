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

/** 로봇에 보낸 지시 1건 (통신 규격 4.4). 작업 단계의 seq 범위를 담는다. */
@Entity
@Table(name = "task_order")
public class TaskOrder {

	static final int REJECT_REASON_MAX_LENGTH = 30;

	@Id
	@GeneratedValue(strategy = GenerationType.IDENTITY)
	private Long id;

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumn(name = "task_id")
	private Task task;

	@Column(nullable = false)
	private String orderId;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private OrderType orderType;

	@Column(nullable = false)
	private int firstStepSeq;

	@Column(nullable = false)
	private int lastStepSeq;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private OrderStatus status;

	private String rejectReason;

	@Enumerated(EnumType.STRING)
	private FailureCode failureCode;

	@Column(nullable = false)
	private Instant sentAt;

	private Instant acceptedAt;

	private Instant finishedAt;

	/**
	 * 로봇 state 에 이 지시가 끝났다고(COMPLETED·FAILED·CANCELLED) 처음 보인 서버 시각 (통신 규격 6.4).
	 * 끝 보고(ORDER_FINISHED)를 기다리는 시간을 여기서부터 센다. 끝 보고가 먼저 왔으면 비어 있다
	 */
	private Instant finishSeenAt;

	/** 끝 보고가 늦다고 관제에 표시한 시각 (API 4.2 order_result_overdue). 끝 보고가 뒤에 와도 남긴다 */
	private Instant resultOverdueAt;

	protected TaskOrder() {
	}

	TaskOrder(Task task, String orderId, OrderType orderType, int firstStepSeq, int lastStepSeq, Instant sentAt) {
		this.task = task;
		this.orderId = orderId;
		this.orderType = orderType;
		this.firstStepSeq = firstStepSeq;
		this.lastStepSeq = lastStepSeq;
		this.status = OrderStatus.SENT;
		this.sentAt = sentAt;
	}

	boolean isAlive() {
		return OrderStatus.ALIVE.contains(status);
	}

	/** 지시 안 단계 순번(1부터)에 해당하는 작업 단계 seq. 범위 밖이면 -1 */
	int taskStepSeq(int orderStepSeq) {
		int seq = firstStepSeq + orderStepSeq - 1;
		return orderStepSeq >= 1 && seq <= lastStepSeq ? seq : -1;
	}

	/** 수락. 응답 없음으로 정리한 뒤 늦게 수락된 것도 받는다 (통신 규격 6.1). 이미 수락했거나 끝났으면 false */
	boolean accept(Instant now) {
		if (status != OrderStatus.SENT && status != OrderStatus.NO_RESPONSE) {
			return false;
		}
		status = OrderStatus.ACCEPTED;
		acceptedAt = now;
		return true;
	}

	boolean reject(String reason, Instant now) {
		if (status != OrderStatus.SENT && status != OrderStatus.NO_RESPONSE) {
			return false;
		}
		status = OrderStatus.REJECTED;
		rejectReason = Texts.truncate(reason, REJECT_REASON_MAX_LENGTH);
		finishedAt = now;
		return true;
	}

	boolean markNoResponse() {
		if (status != OrderStatus.SENT) {
			return false;
		}
		status = OrderStatus.NO_RESPONSE;
		return true;
	}

	/** 수락한 지시가 로봇에 없다 (로봇 재시작 등, 통신 규격 6.4). 수락한 지시만 바꾼다 */
	boolean markLost(Instant now) {
		if (status != OrderStatus.ACCEPTED) {
			return false;
		}
		status = OrderStatus.LOST;
		finishedAt = now;
		return true;
	}

	/** 로봇 state 에 이 지시가 끝났다고 보였다. 살아 있는 지시에 처음 본 때만 남긴다 */
	boolean noteFinishSeen(Instant now) {
		if (!isAlive() || finishSeenAt != null) {
			return false;
		}
		finishSeenAt = now;
		return true;
	}

	/** 로봇이 끝냈다고 알린 지시의 끝 보고가 정한 시간 안에 오지 않았다. 한 번만 표시한다 */
	boolean markResultOverdue(Instant now) {
		if (!isAlive() || finishSeenAt == null || resultOverdueAt != null) {
			return false;
		}
		resultOverdueAt = now;
		return true;
	}

	/** 끝 보고가 늦다고 표시했고 아직 살아 있는 지시인지. 끝 보고가 오거나 지시를 끝내면(LOST) false 가 된다 */
	boolean isResultOverdue() {
		return isAlive() && resultOverdueAt != null;
	}

	/**
	 * 로봇이 지시를 끝냈다. 수락이 보이기 전에 끝난 보고가 와도 받고, 그때는 끝난 보고를 수락으로도 본다
	 * (수락 state 와 단계 보고를 놓친 경우, API 4.2). 이미 끝났거나 거절한 지시면 false
	 */
	boolean finish(OrderReport report, Instant now) {
		if (!isAlive() && status != OrderStatus.NO_RESPONSE) {
			return false;
		}
		if (acceptedAt == null) {
			acceptedAt = now;
		}
		status = switch (report.result()) {
			case COMPLETED -> OrderStatus.COMPLETED;
			case FAILED -> OrderStatus.FAILED;
			case CANCELLED -> OrderStatus.CANCELLED;
		};
		failureCode = report.failureCode();
		finishedAt = now;
		return true;
	}

	public Long getId() {
		return id;
	}

	public String getOrderId() {
		return orderId;
	}

	public OrderType getOrderType() {
		return orderType;
	}

	public int getFirstStepSeq() {
		return firstStepSeq;
	}

	public int getLastStepSeq() {
		return lastStepSeq;
	}

	public OrderStatus getStatus() {
		return status;
	}

	public String getRejectReason() {
		return rejectReason;
	}

	public FailureCode getFailureCode() {
		return failureCode;
	}

	public Instant getSentAt() {
		return sentAt;
	}

	public Instant getAcceptedAt() {
		return acceptedAt;
	}

	public Instant getFinishedAt() {
		return finishedAt;
	}

	public Instant getFinishSeenAt() {
		return finishSeenAt;
	}

	public Instant getResultOverdueAt() {
		return resultOverdueAt;
	}

}

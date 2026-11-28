package com.a201.backend.task;

import java.time.Instant;
import java.util.Optional;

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

import com.a201.backend.auth.AppUser;

/**
 * 운영자의 중단·재개·종료 요청 하나와 로봇의 응답 (FR-23, ERD 5.4). NFR-01 ② 사람 개입 집계의 근거다.
 * 멈춘 작업인데 로봇이 움직여 서버가 보낸 pause 도 여기 남긴다({@link OperatorActionSource#SERVER}). 그것은 사람 개입이 아니다.
 * 즉시 명령을 보낸 조작은 로봇 state 의 actionStates 로, 새 지시로 재개한 조작은 그 지시의 수락·거절로 결과가 정해진다
 * (통신 규격 4.5, 6.1). 조작한 운영자는 V12부터 남긴다.
 */
@Entity
@Table(name = "operator_action")
public class OperatorAction {

	static final int REJECT_REASON_MAX_LENGTH = 30;

	/** 즉시 명령 ID 는 이 앞붙이에 조작 id 를 붙인다 (통신 규격 4.5 actionId) */
	private static final String ACTION_ID_PREFIX = "ia-";

	@Id
	@GeneratedValue(strategy = GenerationType.IDENTITY)
	private Long id;

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumn(name = "task_id")
	private Task task;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private OperatorActionType action;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private OperatorActionSource source;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private OperatorActionResult result;

	/** 끝난 지시를 새 지시로 재개했을 때 그 지시. 즉시 명령을 보냈거나 보내지 않은 조작은 null */
	private String orderId;

	private String rejectReason;

	@Column(nullable = false)
	private Instant requestedAt;

	/**
	 * 조작한 운영자. 서버가 보낸 pause 와 V12 전에 남긴 조작은 비어 있다 (operator_action_user_check).
	 * 응답을 트랜잭션 밖에서 만들어서 함께 읽는다
	 */
	@ManyToOne(fetch = FetchType.EAGER)
	@JoinColumn(name = "user_id")
	private AppUser requestedBy;

	private Instant respondedAt;

	protected OperatorAction() {
	}

	private OperatorAction(Task task, OperatorActionType action, OperatorActionSource source,
			OperatorActionResult result, String orderId, Instant now) {
		this.task = task;
		this.action = action;
		this.source = source;
		this.result = result;
		this.orderId = orderId;
		this.requestedAt = now;
		this.respondedAt = result == OperatorActionResult.PENDING ? null : now;
	}

	/** 즉시 명령을 보내고 결과를 기다리는 조작 */
	static OperatorAction instant(Task task, OperatorActionType action, Instant now) {
		return new OperatorAction(task, action, OperatorActionSource.OPERATOR, OperatorActionResult.PENDING, null, now);
	}

	/** 멈춘 작업인데 로봇이 움직여 서버가 즉시 명령 pause 를 보내는 조작 (통신 규격 6.4) */
	static OperatorAction serverPause(Task task, Instant now) {
		return new OperatorAction(task, OperatorActionType.STOP, OperatorActionSource.SERVER,
				OperatorActionResult.PENDING, null, now);
	}

	/** 새 지시로 재개한 조작. 결과는 그 지시를 따른다 ({@link #followOrder}) */
	static OperatorAction resumedWith(Task task, String orderId, Instant now) {
		return new OperatorAction(task, OperatorActionType.RESUME, OperatorActionSource.OPERATOR,
				OperatorActionResult.PENDING, orderId, now);
	}

	/** 로봇에 보낼 것이 없어 바로 끝난 조작 */
	static OperatorAction notSent(Task task, OperatorActionType action, Instant now) {
		return new OperatorAction(task, action, OperatorActionSource.OPERATOR, OperatorActionResult.NOT_SENT, null,
				now);
	}

	/** 조작 id 로 즉시 명령 ID 를 만든다 */
	public static String actionId(long operatorActionId) {
		return ACTION_ID_PREFIX + operatorActionId;
	}

	/** 즉시 명령 ID 의 조작 id. 서버가 만든 모양이 아니면 empty */
	public static Optional<Long> idOf(String actionId) {
		if (actionId == null || !actionId.startsWith(ACTION_ID_PREFIX)) {
			return Optional.empty();
		}
		try {
			return Optional.of(Long.parseLong(actionId.substring(ACTION_ID_PREFIX.length())));
		}
		catch (NumberFormatException e) {
			return Optional.empty();
		}
	}

	boolean isPending() {
		return result == OperatorActionResult.PENDING;
	}

	/** 즉시 명령을 보냈고 결과를 기다리는지 */
	boolean awaitsInstantAction() {
		return isPending() && orderId == null;
	}

	/**
	 * 로봇 응답을 남긴다. 응답 없음으로 정리한 뒤 늦게 온 응답도 받아 기록을 고친다 (통신 규격 6.1).
	 *
	 * @return 바꿨으면 true. 이미 응답했거나 보내지 않은 조작이면 false
	 */
	boolean respond(boolean accepted, String reason, Instant now) {
		if (result != OperatorActionResult.PENDING && result != OperatorActionResult.NO_ACK) {
			return false;
		}
		result = accepted ? OperatorActionResult.ACCEPTED : OperatorActionResult.REJECTED;
		rejectReason = accepted ? null : Texts.truncate(reason, REJECT_REASON_MAX_LENGTH);
		respondedAt = now;
		return true;
	}

	/** 정한 시간 안에 응답이 없었다. 기다리던 조작만 바꾼다 */
	boolean markNoAck(Instant now) {
		if (!isPending()) {
			return false;
		}
		result = OperatorActionResult.NO_ACK;
		respondedAt = now;
		return true;
	}

	/**
	 * 새 지시로 재개한 조작의 결과를 그 지시의 상태에 맞춘다. 수락하거나 실행한 지시면 받아들인 것이다.
	 * LOST 는 수락한 지시만 될 수 있다.
	 *
	 * @return 바꿨으면 true
	 */
	boolean followOrder(TaskOrder order, Instant now) {
		return switch (order.getStatus()) {
			case SENT -> false;
			case NO_RESPONSE -> markNoAck(now);
			case REJECTED -> respond(false, order.getRejectReason(), now);
			case ACCEPTED, COMPLETED, FAILED, CANCELLED, LOST -> respond(true, null, now);
		};
	}

	public Long getId() {
		return id;
	}

	public Long getTaskId() {
		return task.getId();
	}

	public OperatorActionType getAction() {
		return action;
	}

	public OperatorActionSource getSource() {
		return source;
	}

	public OperatorActionResult getResult() {
		return result;
	}

	public String getOrderId() {
		return orderId;
	}

	public String getRejectReason() {
		return rejectReason;
	}

	public Instant getRequestedAt() {
		return requestedAt;
	}

	public Instant getRespondedAt() {
		return respondedAt;
	}

	/** 조작한 운영자. 서버가 보낸 pause 이거나 V12 전에 남긴 조작이면 null */
	public AppUser getRequestedBy() {
		return requestedBy;
	}

	/** 조작한 운영자를 남긴다. 운영자 조작에만 남긴다 (서버가 보낸 pause 는 사람이 한 조작이 아니다) */
	void requestedBy(AppUser user) {
		if (source != OperatorActionSource.OPERATOR) {
			throw new IllegalStateException("서버가 보낸 조작에는 운영자를 남기지 않는다");
		}
		this.requestedBy = user;
	}

}

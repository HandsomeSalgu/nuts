package com.a201.backend.robot;

import java.time.Instant;

import org.springframework.data.domain.Persistable;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Transient;

/**
 * 받은 로봇 이벤트 (ERD 3.5, V4). eventId 로 중복을 거르고, 지시마다 받은 수를 세어 ORDER_FINISHED 의 eventCount 와 맞춘다.
 * 새 행만 넣으므로 저장할 때 조회하지 않게 {@link Persistable} 로 새 행임을 알린다.
 */
@Entity
@Table(name = "received_robot_event")
class ReceivedRobotEvent implements Persistable<String> {

	@Id
	private String eventId;

	@Column(nullable = false)
	private String robotId;

	private String orderId;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private RobotEventType type;

	@Column(nullable = false)
	private Instant receivedAt;

	/** 그 지시의 다른 이벤트를 기다리는 ORDER_FINISHED 의 원문. 넘기면 비운다 */
	private String heldPayload;

	@Transient
	private boolean isNew;

	protected ReceivedRobotEvent() {
	}

	ReceivedRobotEvent(RobotEvent event, String robotId, Instant receivedAt, String heldPayload) {
		this.eventId = event.eventId();
		this.robotId = robotId;
		this.orderId = event.orderId();
		this.type = event.type();
		this.receivedAt = receivedAt;
		this.heldPayload = heldPayload;
		this.isNew = true;
	}

	@Override
	public String getId() {
		return eventId;
	}

	@Override
	public boolean isNew() {
		return isNew;
	}

	String getRobotId() {
		return robotId;
	}

	String getOrderId() {
		return orderId;
	}

	Instant getReceivedAt() {
		return receivedAt;
	}

	String getHeldPayload() {
		return heldPayload;
	}

}

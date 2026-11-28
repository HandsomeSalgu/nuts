package com.a201.backend.robot;

import java.time.Instant;

import com.a201.backend.task.Texts;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/**
 * 로봇 연결·정지·고장 기록 1건 (ERD 5.2 robot_event, V7, API 8.3). 작업 상태와 상관없이 남긴다.
 * 받은 메시지 기록({@link ReceivedRobotEvent})과는 따로다. 이 표는 사람이 볼 사건만 남긴다.
 */
@Entity
@Table(name = "robot_event")
public class RobotEventLog {

	public static final int DETAIL_MAX_LENGTH = 500;

	@Id
	@GeneratedValue(strategy = GenerationType.IDENTITY)
	private Long id;

	@Column(nullable = false)
	private String robotId;

	/** 그때 그 로봇이 맡고 있던 작업 (RUNNING·HALTED). 없으면 null */
	private Long taskId;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private RobotEventLogType type;

	private String detail;

	@Column(nullable = false)
	private Instant occurredAt;

	@Column(nullable = false)
	private Instant receivedAt;

	protected RobotEventLog() {
	}

	RobotEventLog(String robotId, Long taskId, RobotEventLogType type, String detail, Instant occurredAt,
			Instant receivedAt) {
		this.robotId = robotId;
		this.taskId = taskId;
		this.type = type;
		this.detail = Texts.truncate(detail, DETAIL_MAX_LENGTH);
		this.occurredAt = occurredAt;
		this.receivedAt = receivedAt;
	}

	public Long getId() {
		return id;
	}

	public String getRobotId() {
		return robotId;
	}

	public Long getTaskId() {
		return taskId;
	}

	public RobotEventLogType getType() {
		return type;
	}

	public String getDetail() {
		return detail;
	}

	public Instant getOccurredAt() {
		return occurredAt;
	}

	public Instant getReceivedAt() {
		return receivedAt;
	}

}

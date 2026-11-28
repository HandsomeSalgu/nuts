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

/**
 * 작업 상태가 바뀐 기록 하나 (API 4.4 타임라인의 STATUS 항목).
 * 지시 단위로 진행하면 같은 지시를 이어 가는 재개처럼 다른 기록에 시각이 남지 않는 전이가 있어, 바뀔 때마다 남긴다 (ERD 3.4).
 */
@Entity
@Table(name = "task_status_change")
public class TaskStatusChange {

	@Id
	@GeneratedValue(strategy = GenerationType.IDENTITY)
	private Long id;

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumn(name = "task_id")
	private Task task;

	@Column(nullable = false)
	private Instant changedAt;

	/** 바뀌기 전 상태. 작업이 만들어질 때는 null */
	@Enumerated(EnumType.STRING)
	private TaskStatus fromStatus;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private TaskStatus toStatus;

	/** HALTED 로 바뀐 이유. 다른 변화는 null */
	@Enumerated(EnumType.STRING)
	private FailureCode reason;

	protected TaskStatusChange() {
	}

	TaskStatusChange(Task task, Instant changedAt, TaskStatus fromStatus, TaskStatus toStatus, FailureCode reason) {
		this.task = task;
		this.changedAt = changedAt;
		this.fromStatus = fromStatus;
		this.toStatus = toStatus;
		this.reason = reason;
	}

	public Instant getChangedAt() {
		return changedAt;
	}

	public TaskStatus getFromStatus() {
		return fromStatus;
	}

	public TaskStatus getToStatus() {
		return toStatus;
	}

	public FailureCode getReason() {
		return reason;
	}

}

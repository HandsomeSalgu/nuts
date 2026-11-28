package com.a201.backend.task;

import java.time.Instant;

import jakarta.persistence.Column;
import jakarta.persistence.Embeddable;
import jakarta.persistence.FetchType;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;

import com.a201.backend.auth.AppUser;

/**
 * 운영자가 정비를 승인하거나 거절한 기록 (아키텍처 개정 E 3-3, API 4.13, ERD 3.2).
 * 승인을 거치는 작업이 승인을 기다리는 동안 한 번만 남긴다. 운영자 조작(operator_action)과 따로 둔다.
 */
@Embeddable
public class TaskApproval {

	/** 메모 최대 길이. task.approval_note 칼럼과 같다 (TaskSchemaTests) */
	public static final int NOTE_MAX_LENGTH = 500;

	@Column(name = "approval_approved")
	private Boolean approved;

	@Column(name = "approval_note")
	private String note;

	@Column(name = "approval_decided_at")
	private Instant decidedAt;

	/** 승인·거절한 운영자. 응답을 트랜잭션 밖에서 만들어서(open-in-view 끔) 작업과 함께 읽는다 */
	@ManyToOne(fetch = FetchType.EAGER)
	@JoinColumn(name = "approval_decided_by")
	private AppUser decidedBy;

	protected TaskApproval() {
	}

	TaskApproval(boolean approved, String note, AppUser decidedBy, Instant decidedAt) {
		this.approved = approved;
		this.note = note;
		this.decidedBy = decidedBy;
		this.decidedAt = decidedAt;
	}

	/** 승인했으면 true, 거절했으면 false */
	public boolean isApproved() {
		return approved;
	}

	public String getNote() {
		return note;
	}

	public Instant getDecidedAt() {
		return decidedAt;
	}

	public AppUser getDecidedBy() {
		return decidedBy;
	}

}

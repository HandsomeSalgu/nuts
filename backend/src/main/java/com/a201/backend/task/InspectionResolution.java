package com.a201.backend.task;

import java.time.Instant;

import jakarta.persistence.Column;
import jakarta.persistence.Embeddable;
import jakarta.persistence.FetchType;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;

import com.a201.backend.auth.AppUser;

/**
 * 점검 요청(ESCALATED 작업)을 처리한 기록 (FR-04, API 5.2, ERD 3.2). 한 번만 남긴다.
 * 처리한 운영자는 V12부터 남긴다.
 */
@Embeddable
public class InspectionResolution {

	/** 메모 최대 길이. task.inspection_note 칼럼과 같다 (TaskSchemaTests) */
	public static final int NOTE_MAX_LENGTH = 500;

	@Column(name = "inspection_note")
	private String note;

	@Column(name = "inspection_resolved_at")
	private Instant resolvedAt;

	/** 처리한 운영자. V12 전에 남긴 처리는 비어 있다. 함께 읽는 이유는 {@link TaskReview} 와 같다 */
	@ManyToOne(fetch = FetchType.EAGER)
	@JoinColumn(name = "inspection_resolved_by")
	private AppUser resolvedBy;

	protected InspectionResolution() {
	}

	InspectionResolution(String note, AppUser resolvedBy, Instant resolvedAt) {
		this.note = note;
		this.resolvedBy = resolvedBy;
		this.resolvedAt = resolvedAt;
	}

	public String getNote() {
		return note;
	}

	public Instant getResolvedAt() {
		return resolvedAt;
	}

	/** 처리한 운영자. V12 전에 남긴 처리면 null */
	public AppUser getResolvedBy() {
		return resolvedBy;
	}

}

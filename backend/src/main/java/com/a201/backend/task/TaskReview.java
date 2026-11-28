package com.a201.backend.task;

import java.time.Instant;

import jakarta.persistence.Column;
import jakarta.persistence.Embeddable;
import jakarta.persistence.FetchType;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;

import com.a201.backend.auth.AppUser;

/**
 * 사람이 작업 결과를 확인한 기록 (FR-19, API 4.8, ERD 3.2). COMPLETED 작업에 한 번만 남긴다.
 * 확인한 운영자는 V12부터 남긴다.
 */
@Embeddable
public class TaskReview {

	/** 메모 최대 길이. task.review_note 칼럼과 같다 (TaskSchemaTests) */
	public static final int NOTE_MAX_LENGTH = 500;

	@Column(name = "review_passed")
	private Boolean passed;

	@Column(name = "review_note")
	private String note;

	@Column(name = "reviewed_at")
	private Instant reviewedAt;

	/**
	 * 확인한 운영자. V12 전에 남긴 확인은 비어 있다. 응답을 트랜잭션 밖에서 만들어서(open-in-view 끔) 작업과 함께 읽는다.
	 * 계정은 몇 개뿐이다
	 */
	@ManyToOne(fetch = FetchType.EAGER)
	@JoinColumn(name = "reviewed_by")
	private AppUser reviewedBy;

	protected TaskReview() {
	}

	TaskReview(boolean passed, String note, AppUser reviewedBy, Instant reviewedAt) {
		this.passed = passed;
		this.note = note;
		this.reviewedBy = reviewedBy;
		this.reviewedAt = reviewedAt;
	}

	public boolean isPassed() {
		return passed;
	}

	public String getNote() {
		return note;
	}

	public Instant getReviewedAt() {
		return reviewedAt;
	}

	/** 확인한 운영자. V12 전에 남긴 확인이면 null */
	public AppUser getReviewedBy() {
		return reviewedBy;
	}

}

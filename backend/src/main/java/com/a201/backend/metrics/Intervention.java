package com.a201.backend.metrics;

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

import com.a201.backend.auth.AppUser;

/**
 * 서버가 모르는 사람 개입 하나를 작업이 끝난 뒤 남긴 기록 (ERD 3.6, API 4.9, -154).
 * 운영자 조작(operator_action)과 함께 NFR-01 사람 개입으로 센다. 잘못 남긴 기록은 지운다.
 */
@Entity
@Table(name = "task_intervention")
public class Intervention {

	/** 메모 최대 길이. task_intervention.note 칼럼과 같다 (TaskSchemaTests) */
	public static final int NOTE_MAX_LENGTH = 500;

	@Id
	@GeneratedValue(strategy = GenerationType.IDENTITY)
	private Long id;

	@Column(nullable = false)
	private Long taskId;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private InterventionPhase phase;

	/** 단계 안(STEP)이면 task_step.seq, 아니면 null */
	private Integer stepSeq;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private InterventionType type;

	private String note;

	/** 기록을 남긴 시각. 개입이 일어난 시각이 아니다 */
	@Column(nullable = false)
	private Instant recordedAt;

	/** 기록을 남긴 운영자. V12 전에 남긴 기록은 비어 있다. 응답을 트랜잭션 밖에서 만들어서 함께 읽는다 */
	@ManyToOne(fetch = FetchType.EAGER)
	@JoinColumn(name = "recorded_by")
	private AppUser recordedBy;

	protected Intervention() {
	}

	Intervention(long taskId, InterventionPhase phase, Integer stepSeq, InterventionType type, String note,
			AppUser recordedBy, Instant recordedAt) {
		this.taskId = taskId;
		this.phase = phase;
		this.stepSeq = stepSeq;
		this.type = type;
		this.note = note;
		this.recordedBy = recordedBy;
		this.recordedAt = recordedAt;
	}

	public Long getId() {
		return id;
	}

	public Long getTaskId() {
		return taskId;
	}

	public InterventionPhase getPhase() {
		return phase;
	}

	public Integer getStepSeq() {
		return stepSeq;
	}

	public InterventionType getType() {
		return type;
	}

	public String getNote() {
		return note;
	}

	public Instant getRecordedAt() {
		return recordedAt;
	}

	/** 기록을 남긴 운영자. V12 전에 남긴 기록이면 null */
	public AppUser getRecordedBy() {
		return recordedBy;
	}

}

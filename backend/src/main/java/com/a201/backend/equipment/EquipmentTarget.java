package com.a201.backend.equipment;

import java.util.Objects;

import jakarta.persistence.Column;
import jakarta.persistence.Embeddable;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;

/**
 * 설비의 작업 부위 (ERD 4.2). target_id 는 이미지 detection(AI)이 내는 이름과 같아야 한다.
 * 작업은 부위를 외래키로 묶지 않으므로 목록에서 지워도 지난 작업 기록은 남는다.
 */
@Embeddable
public class EquipmentTarget {

	public static final int DESCRIPTION_MAX_LENGTH = 100;

	@Column(nullable = false)
	private String targetId;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private TargetType targetType;

	private String description;

	protected EquipmentTarget() {
	}

	public EquipmentTarget(String targetId, TargetType targetType, String description) {
		this.targetId = Objects.requireNonNull(targetId);
		this.targetType = Objects.requireNonNull(targetType);
		this.description = description;
	}

	public String getTargetId() {
		return targetId;
	}

	public TargetType getTargetType() {
		return targetType;
	}

	public String getDescription() {
		return description;
	}

}

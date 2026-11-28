package com.a201.backend.equipment;

/** 설비 등록(API 6.3)이나 설비 장치의 보고(6.4, 7.1)를 지금 상태로는 받을 수 없다. */
public class EquipmentConflictException extends RuntimeException {

	/** API 오류의 code 로 그대로 나간다 (ErrorCode). */
	public enum Reason {
		/** 같은 ID 의 설비가 이미 있다 */
		EQUIPMENT_ID_TAKEN,
		/** 꺼진(active: false) 설비다 */
		EQUIPMENT_INACTIVE
	}

	private final Reason reason;

	public EquipmentConflictException(Reason reason, String message) {
		super(message);
		this.reason = reason;
	}

	public Reason reason() {
		return reason;
	}

}

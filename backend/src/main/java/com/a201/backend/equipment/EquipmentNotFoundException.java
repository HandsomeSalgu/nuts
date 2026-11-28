package com.a201.backend.equipment;

public class EquipmentNotFoundException extends RuntimeException {

	public EquipmentNotFoundException(String equipmentId) {
		super("등록되지 않은 설비다: " + equipmentId);
	}

}

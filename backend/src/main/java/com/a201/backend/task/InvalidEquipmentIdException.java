package com.a201.backend.task;

public class InvalidEquipmentIdException extends IllegalArgumentException {

	public InvalidEquipmentIdException(String equipmentId) {
		super("설비 ID 형식이 맞지 않다 (영문 소문자·숫자·-·_, 50자 이하): " + equipmentId);
	}

}

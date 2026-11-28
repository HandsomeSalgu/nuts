package com.a201.backend.task;

/** 등록된 설비 (API 6.1). 작업은 등록된 설비에만 만든다 (task.equipment_id 외래키). */
public interface EquipmentRegistry {

	/** @param equipmentId 정규화한 설비 ID ({@link EquipmentIds#normalize}) */
	boolean isRegistered(String equipmentId);

}

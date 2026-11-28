package com.a201.backend.equipment.api;

import static com.a201.backend.task.api.TaskResponse.kst;

import java.time.OffsetDateTime;
import java.util.List;

import com.a201.backend.equipment.Equipment;
import com.a201.backend.equipment.EquipmentTarget;
import com.a201.backend.equipment.OpenTasks.OpenTask;
import com.a201.backend.equipment.TargetType;
import com.a201.backend.equipment.VibrationLatest.Vibration;
import com.a201.backend.equipment.VibrationLevel;

import com.fasterxml.jackson.annotation.JsonInclude;

/**
 * 설비 하나 (API 6.1 항목, 6.2).
 *
 * @param vibration 서버 메모리의 가장 최근 판정. 받은 적이 없으면 null
 * @param openTask  끝나지 않은 작업. 없으면 null
 * @param targets   작업 부위. 목록(6.1)에서는 빠진다
 */
public record EquipmentResponse(
		String id,
		String name,
		String location,
		boolean active,
		VibrationView vibration,
		OpenTaskView openTask,
		@JsonInclude(JsonInclude.Include.NON_NULL) List<TargetView> targets) {

	static EquipmentResponse summary(Equipment equipment, Vibration vibration, OpenTask openTask) {
		return new EquipmentResponse(equipment.getId(), equipment.getName(), equipment.getLocation(),
				equipment.isActive(), VibrationView.from(vibration), OpenTaskView.from(openTask), null);
	}

	static EquipmentResponse detail(Equipment equipment, Vibration vibration, OpenTask openTask) {
		return new EquipmentResponse(equipment.getId(), equipment.getName(), equipment.getLocation(),
				equipment.isActive(), VibrationView.from(vibration), OpenTaskView.from(openTask),
				equipment.getTargets().stream().map(TargetView::from).toList());
	}

	/** @param level 기준선이 없으면 null */
	public record VibrationView(VibrationLevel level, OffsetDateTime measuredAt) {

		static VibrationView from(Vibration vibration) {
			return vibration == null ? null : new VibrationView(vibration.level(), kst(vibration.measuredAt()));
		}

	}

	public record OpenTaskView(long id, String status) {

		static OpenTaskView from(OpenTask task) {
			return task == null ? null : new OpenTaskView(task.id(), task.status());
		}

	}

	public record TargetView(String targetId, TargetType targetType, String description) {

		static TargetView from(EquipmentTarget target) {
			return new TargetView(target.getTargetId(), target.getTargetType(), target.getDescription());
		}

	}

}

package com.a201.backend.equipment;

import java.time.Clock;
import java.util.List;

import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.a201.backend.equipment.EquipmentConflictException.Reason;
import com.a201.backend.task.EquipmentIds;
import com.a201.backend.task.EquipmentRegistry;

/** 설비와 작업 부위 등록·조회 (API 6.1~6.3). */
@Service
public class EquipmentService implements EquipmentRegistry {

	private final EquipmentRepository equipment;

	private final Clock clock;

	EquipmentService(EquipmentRepository equipment, Clock clock) {
		this.equipment = equipment;
		this.clock = clock;
	}

	/** 설비 수가 적어 나눠 받지 않는다 (API 6.1) */
	@Transactional(readOnly = true)
	public List<Equipment> list() {
		return equipment.findAllByOrderByIdAsc();
	}

	/** 작업을 만들 수 있는 설비인지. 꺼진 설비도 등록된 설비다 */
	@Override
	@Transactional(readOnly = true)
	public boolean isRegistered(String equipmentId) {
		return equipment.existsById(equipmentId);
	}

	/** 작업 부위까지 불러온 설비 (API 6.2) */
	@Transactional(readOnly = true)
	public Equipment get(String equipmentId) {
		String id = EquipmentIds.normalize(equipmentId);
		return equipment.findWithTargetsById(id).orElseThrow(() -> new EquipmentNotFoundException(id));
	}

	/**
	 * 설비 장치가 보고를 올릴 수 있는 설비인지 본다 (API 6.4, 7.1).
	 *
	 * @return 정규화한 설비 ID
	 * @throws EquipmentNotFoundException  등록되지 않은 설비
	 * @throws EquipmentConflictException 꺼진 설비 (EQUIPMENT_INACTIVE)
	 */
	@Transactional(readOnly = true)
	public String requireActive(String equipmentId) {
		String id = EquipmentIds.normalize(equipmentId);
		Equipment found = equipment.findById(id).orElseThrow(() -> new EquipmentNotFoundException(id));
		if (!found.isActive()) {
			throw new EquipmentConflictException(Reason.EQUIPMENT_INACTIVE, "꺼진 설비다: " + id);
		}
		return id;
	}

	/** @param equipmentId 앞뒤 공백을 지우고 소문자로 바꿔 저장한다 (EquipmentIds) */
	@Transactional
	public Equipment register(String equipmentId, String name, String location) {
		String id = EquipmentIds.normalize(equipmentId);
		if (equipment.existsById(id)) {
			throw idTaken(id);
		}
		try {
			return equipment.saveAndFlush(new Equipment(id, name.strip(), blankToNull(location), clock.instant()));
		}
		catch (DataIntegrityViolationException e) {
			// 같은 ID 를 동시에 등록했다 (equipment_pkey)
			throw idTaken(id);
		}
	}

	/** 이름·위치·사용 여부를 바꾼다. null 인 값은 그대로 둔다. 위치를 빈 문자열로 주면 지운다 */
	@Transactional
	public Equipment update(String equipmentId, String name, String location, Boolean active) {
		Equipment found = get(equipmentId);
		if (name != null) {
			found.rename(name.strip());
		}
		if (location != null) {
			found.relocate(blankToNull(location));
		}
		if (active != null) {
			found.changeActive(active);
		}
		return found;
	}

	/**
	 * 작업 부위 목록을 통째로 바꾼다 (API 6.3 PUT). 목록에서 빠진 부위는 지운다.
	 * target_id 는 설비 ID 와 같은 규칙으로 정규화한다. 같은 부위가 두 번 있으면 IllegalArgumentException.
	 */
	@Transactional
	public Equipment replaceTargets(String equipmentId, List<EquipmentTarget> targets) {
		Equipment found = get(equipmentId);
		List<EquipmentTarget> normalized = targets.stream()
			.map(target -> new EquipmentTarget(EquipmentIds.normalizeBoltId(target.getTargetId()),
					target.getTargetType(), blankToNull(target.getDescription())))
			.toList();
		long distinct = normalized.stream().map(EquipmentTarget::getTargetId).distinct().count();
		if (distinct != normalized.size()) {
			throw new IllegalArgumentException("targets: 같은 target_id 가 두 번 있다");
		}
		found.replaceTargets(normalized);
		// 지운 부위와 새 부위의 target_id 가 같아도 PK 가 겹치지 않게 지우기를 먼저 반영한다
		equipment.flush();
		return found;
	}

	private static EquipmentConflictException idTaken(String id) {
		return new EquipmentConflictException(Reason.EQUIPMENT_ID_TAKEN, "이미 등록된 설비 ID 다: " + id);
	}

	private static String blankToNull(String value) {
		return value == null || value.isBlank() ? null : value.strip();
	}

}

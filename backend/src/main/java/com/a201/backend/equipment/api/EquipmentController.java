package com.a201.backend.equipment.api;

import java.net.URI;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.a201.backend.equipment.Equipment;
import com.a201.backend.equipment.EquipmentService;
import com.a201.backend.equipment.EquipmentTarget;
import com.a201.backend.equipment.OpenTasks;
import com.a201.backend.equipment.OpenTasks.OpenTask;
import com.a201.backend.equipment.TargetType;
import com.a201.backend.equipment.VibrationLatest;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * 설비 목록·상세 (API 6.1, 6.2)와 설비·작업 부위 등록·수정 (API 6.3, 관리자). #100.
 * 등록·수정은 SecurityConfig 가 관리자만 들인다. 설비는 지우지 않고 active: false 로 끈다.
 */
@RestController
@RequestMapping("/api/equipment")
class EquipmentController {

	/** 설비·부위 ID 규칙 (API 2.2). 앞뒤 공백과 대문자는 서버가 정규화한다 */
	static final String ID_PATTERN = "\\s*[A-Za-z0-9][A-Za-z0-9_-]{0,49}\\s*";

	static final String ID_MESSAGE = "영문·숫자·-·_ 50자 이하, 첫 글자는 영문·숫자";

	private final EquipmentService equipment;

	private final VibrationLatest latest;

	private final OpenTasks openTasks;

	EquipmentController(EquipmentService equipment, VibrationLatest latest, OpenTasks openTasks) {
		this.equipment = equipment;
		this.latest = latest;
		this.openTasks = openTasks;
	}

	/** 설비 수가 적어 나눠 받지 않는다 */
	@GetMapping
	Items list() {
		Map<String, OpenTask> open = openTasks.byEquipment();
		return new Items(equipment.list()
			.stream()
			.map(item -> EquipmentResponse.summary(item, latest.of(item.getId()).orElse(null), open.get(item.getId())))
			.toList());
	}

	@GetMapping("/{equipmentId}")
	EquipmentResponse get(@PathVariable String equipmentId) {
		return detail(equipment.get(equipmentId));
	}

	@PostMapping
	ResponseEntity<EquipmentResponse> register(@Valid @RequestBody CreateEquipmentRequest request) {
		Equipment created = equipment.register(request.id(), request.name(), request.location());
		return ResponseEntity.created(URI.create("/api/equipment/" + created.getId())).body(detail(created));
	}

	/** 빠지거나 null 인 값은 바꾸지 않는다. location 을 빈 문자열로 주면 지운다 */
	@PatchMapping("/{equipmentId}")
	EquipmentResponse update(@PathVariable String equipmentId, @Valid @RequestBody UpdateEquipmentRequest request) {
		return detail(equipment.update(equipmentId, request.name(), request.location(), request.active()));
	}

	/** 작업 부위 목록을 통째로 바꾼다. 목록에서 빠진 부위는 지운다. 응답은 6.2 */
	@PutMapping("/{equipmentId}/targets")
	EquipmentResponse replaceTargets(@PathVariable String equipmentId,
			@Valid @RequestBody ReplaceTargetsRequest request) {
		Set<String> seen = new HashSet<>();
		for (TargetRequest target : request.targets()) {
			if (!seen.add(target.targetId().strip().toLowerCase(java.util.Locale.ROOT))) {
				throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
						"targets: 같은 target_id 가 두 번 있다: " + target.targetId().strip());
			}
		}
		List<EquipmentTarget> targets = request.targets()
			.stream()
			.map(target -> new EquipmentTarget(target.targetId(), target.targetType(), target.description()))
			.toList();
		return detail(equipment.replaceTargets(equipmentId, targets));
	}

	private EquipmentResponse detail(Equipment found) {
		return EquipmentResponse.detail(found, latest.of(found.getId()).orElse(null), openTasks.of(found.getId()));
	}

	record Items(List<EquipmentResponse> items) {

	}

	record CreateEquipmentRequest(
			@NotBlank @Pattern(regexp = ID_PATTERN, message = ID_MESSAGE) String id,
			@NotBlank @Size(max = Equipment.NAME_MAX_LENGTH) String name,
			@Size(max = Equipment.LOCATION_MAX_LENGTH) String location) {

	}

	record UpdateEquipmentRequest(
			@Pattern(regexp = ".*\\S.*", message = "비어 있을 수 없다") @Size(max = Equipment.NAME_MAX_LENGTH) String name,
			@Size(max = Equipment.LOCATION_MAX_LENGTH) String location,
			Boolean active) {

	}

	/** @param targets 빈 목록이면 부위를 모두 지운다 */
	record ReplaceTargetsRequest(@NotNull List<@Valid @NotNull TargetRequest> targets) {

	}

	record TargetRequest(
			@NotBlank @Pattern(regexp = ID_PATTERN, message = ID_MESSAGE) String targetId,
			@NotNull TargetType targetType,
			@Size(max = EquipmentTarget.DESCRIPTION_MAX_LENGTH) String description) {

	}

}

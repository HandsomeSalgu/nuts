package com.a201.backend.equipment;

import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Objects;

import jakarta.persistence.CollectionTable;
import jakarta.persistence.Column;
import jakarta.persistence.ElementCollection;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.OrderBy;
import jakarta.persistence.Table;

/**
 * 설비 (ERD 4.1). 관리자가 API 6.3 으로 등록·수정하고, 지우지 않고 끈다 (C-2 나 안).
 * ID 는 통신 규격의 equipment_id 문자열 그대로다 (EquipmentIds).
 */
@Entity
@Table(name = "equipment")
public class Equipment {

	public static final int NAME_MAX_LENGTH = 100;

	public static final int LOCATION_MAX_LENGTH = 100;

	@Id
	private String id;

	@Column(nullable = false)
	private String name;

	private String location;

	@Column(nullable = false)
	private boolean active;

	@Column(nullable = false)
	private Instant createdAt;

	/** 목록을 통째로 바꾸므로(API 6.3 PUT) 따로 엔티티를 두지 않는다. 화면이 같은 순서로 보게 ID 순으로 읽는다 */
	@ElementCollection
	@CollectionTable(name = "equipment_target", joinColumns = @JoinColumn(name = "equipment_id"))
	@OrderBy("targetId")
	private List<EquipmentTarget> targets = new ArrayList<>();

	protected Equipment() {
	}

	Equipment(String id, String name, String location, Instant createdAt) {
		this.id = Objects.requireNonNull(id);
		this.name = Objects.requireNonNull(name);
		this.location = location;
		this.active = true;
		this.createdAt = Objects.requireNonNull(createdAt);
	}

	void rename(String name) {
		this.name = Objects.requireNonNull(name);
	}

	void relocate(String location) {
		this.location = location;
	}

	void changeActive(boolean active) {
		this.active = active;
	}

	/** DB 에서 읽을 때(@OrderBy)와 같은 순서로 둔다. 바꾼 직후의 응답도 ID 순이다 */
	void replaceTargets(List<EquipmentTarget> targets) {
		this.targets.clear();
		this.targets.addAll(targets);
		this.targets.sort(Comparator.comparing(EquipmentTarget::getTargetId));
	}

	public String getId() {
		return id;
	}

	public String getName() {
		return name;
	}

	public String getLocation() {
		return location;
	}

	public boolean isActive() {
		return active;
	}

	public Instant getCreatedAt() {
		return createdAt;
	}

	public List<EquipmentTarget> getTargets() {
		return List.copyOf(targets);
	}

}

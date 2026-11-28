package com.a201.backend.task;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.Set;
import java.util.stream.Collectors;

import org.springframework.data.jpa.domain.Specification;

/**
 * 작업 목록 조건 (API 4.3). 비어 있는 조건은 걸지 않는다.
 *
 * @param statuses    이 중 하나인 작업. 비어 있으면 모든 상태. null 항목은 뺀다
 *                    (쿼리 `status=PENDING,` 의 빈 항목을 Spring 이 null 로 바꾼다)
 * @param equipmentId 설비. {@link EquipmentIds#normalize} 로 정규화한다. 비어 있으면 모든 설비
 * @param from        생성 시각이 이 시각 이상
 * @param to          생성 시각이 이 시각 미만
 * @param review      사람 결과 확인 (FR-19). null 이면 조건 없음
 * @param inspection  점검 요청 처리 (FR-04, API 5.1). null 이면 조건 없음
 */
public record TaskFilter(Set<TaskStatus> statuses, String equipmentId, Instant from, Instant to, Review review,
		Inspection inspection) {

	/** 결과 확인 조건 */
	public enum Review {
		/** COMPLETED 인데 확인 전 */
		PENDING,
		/** 확인함 */
		DONE
	}

	/** 점검 요청 조건 */
	public enum Inspection {
		/** ESCALATED 인데 처리 전 (열린 점검 요청) */
		OPEN,
		/** 처리함 */
		RESOLVED
	}

	public TaskFilter {
		statuses = statuses == null ? Set.of()
				: statuses.stream().filter(Objects::nonNull).collect(Collectors.toUnmodifiableSet());
		equipmentId = (equipmentId == null || equipmentId.isBlank()) ? null : EquipmentIds.normalize(equipmentId);
	}

	Specification<Task> toSpecification() {
		List<Specification<Task>> conditions = new ArrayList<>();
		if (!statuses.isEmpty()) {
			conditions.add((task, query, cb) -> task.get("status").in(statuses));
		}
		if (equipmentId != null) {
			conditions.add((task, query, cb) -> cb.equal(task.get("equipmentId"), equipmentId));
		}
		if (from != null) {
			conditions.add((task, query, cb) -> cb.greaterThanOrEqualTo(task.<Instant>get("createdAt"), from));
		}
		if (to != null) {
			conditions.add((task, query, cb) -> cb.lessThan(task.<Instant>get("createdAt"), to));
		}
		if (review != null) {
			conditions.add((task, query, cb) -> switch (review) {
				case PENDING -> cb.and(cb.equal(task.get("status"), TaskStatus.COMPLETED),
						cb.isNull(task.get("review").get("passed")));
				case DONE -> cb.isNotNull(task.get("review").get("passed"));
			});
		}
		if (inspection != null) {
			conditions.add((task, query, cb) -> switch (inspection) {
				case OPEN -> cb.and(cb.equal(task.get("status"), TaskStatus.ESCALATED),
						cb.isNull(task.get("inspectionResolution").get("resolvedAt")));
				case RESOLVED -> cb.isNotNull(task.get("inspectionResolution").get("resolvedAt"));
			});
		}
		return Specification.allOf(conditions);
	}

}

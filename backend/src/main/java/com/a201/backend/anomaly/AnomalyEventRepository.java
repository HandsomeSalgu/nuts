package com.a201.backend.anomaly;

import java.time.Instant;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

interface AnomalyEventRepository extends JpaRepository<AnomalyEvent, Long>, JpaSpecificationExecutor<AnomalyEvent> {

	Optional<AnomalyEvent> findByExternalId(String externalId);

	/** 아직 끝나지 않은 이상 구간에서 이미 출동했는지 (SUPPRESSED) */
	boolean existsByEquipmentIdAndClearedAtIsNullAndDisposition(String equipmentId, AnomalyDisposition disposition);

	/**
	 * 그 설비의 끝나지 않은 이상 구간을 끝낸다. 그 측정 뒤에 감지된 이벤트는 그대로 둔다 (늦게 온 정상 요약이
	 * 새 구간을 끝내지 않게).
	 *
	 * @return 끝낸 이벤트 수
	 */
	@Modifying
	@Query("""
			update AnomalyEvent e set e.clearedAt = :clearedAt
			where e.equipmentId = :equipmentId and e.clearedAt is null and e.detectedAt <= :clearedAt
			""")
	int clear(@Param("equipmentId") String equipmentId, @Param("clearedAt") Instant clearedAt);

}

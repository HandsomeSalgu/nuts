package com.a201.backend.metrics;

import java.util.Collection;
import java.util.List;

import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.Repository;
import org.springframework.data.repository.query.Param;

import com.a201.backend.anomaly.AnomalyEvent;
import com.a201.backend.equipment.MeasurementSource;

/**
 * 회차 표 "이상 신호 데이터 출처" 칸(API 4.10, ERD 6장)에 쓸 이상 이벤트의 데이터 출처 (NFR-04).
 * 이상 이벤트 쪽(-102) 저장소는 패키지 밖에 열려 있지 않아, 읽기만 하는 조회를 여기에 둔다.
 */
interface AnomalySourceRepository extends Repository<AnomalyEvent, Long> {

	@Query("select e.id as id, e.source as source from AnomalyEvent e where e.id in :ids")
	List<EventSource> findSources(@Param("ids") Collection<Long> ids);

	interface EventSource {

		Long getId();

		MeasurementSource getSource();

	}

}

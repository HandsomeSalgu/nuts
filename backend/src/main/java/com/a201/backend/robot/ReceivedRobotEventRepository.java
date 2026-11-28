package com.a201.backend.robot;

import java.time.Instant;
import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

interface ReceivedRobotEventRepository extends JpaRepository<ReceivedRobotEvent, String> {

	/** 그 지시에서 받은 이벤트 수. ORDER_FINISHED 의 eventCount 는 자기 자신을 세지 않는다 (통신 규격 4.3) */
	default long countBeforeFinished(String orderId) {
		return countByOrderIdAndTypeNot(orderId, RobotEventType.ORDER_FINISHED);
	}

	long countByOrderIdAndTypeNot(String orderId, RobotEventType type);

	/** 그 지시의 기다리는 ORDER_FINISHED. 지시마다 ORDER_FINISHED 는 1건이다 */
	Optional<ReceivedRobotEvent> findFirstByOrderIdAndHeldPayloadIsNotNull(String orderId);

	/** 기다린 시간이 다 된 ORDER_FINISHED. 받은 순서대로 */
	List<ReceivedRobotEvent> findByHeldPayloadIsNotNullAndReceivedAtLessThanEqualOrderByReceivedAt(Instant cutoff);

	/**
	 * 기다리던 ORDER_FINISHED 를 넘기는 쪽으로 정한다. 로봇 메시지를 받는 쪽과 1초 확인이 함께 넘기려 해도
	 * 행 잠금으로 한쪽만 1을 받는다.
	 */
	@Modifying(flushAutomatically = true)
	@Query("update ReceivedRobotEvent e set e.heldPayload = null where e.eventId = :eventId and e.heldPayload is not null")
	int release(@Param("eventId") String eventId);

}

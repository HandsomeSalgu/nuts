package com.a201.backend.task;

import java.time.Instant;
import java.util.Collection;
import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import jakarta.persistence.LockModeType;

import com.a201.backend.auth.AppUser;

public interface TaskRepository extends JpaRepository<Task, Long>, JpaSpecificationExecutor<Task> {

	boolean existsByEquipmentIdAndStatusIn(String equipmentId, Collection<TaskStatus> statuses);

	boolean existsByRobotIdAndStatusIn(String robotId, Collection<TaskStatus> statuses);

	/** RUNNING·HALTED 는 로봇당 1건이라(task_in_progress_robot_uk) 많아야 1건이다. */
	Optional<Task> findByRobotIdAndStatusIn(String robotId, Collection<TaskStatus> statuses);

	@EntityGraph(attributePaths = "steps")
	Optional<Task> findWithStepsById(long id);

	/**
	 * 기록에 남길 운영자 계정 (누가 했는지). 계정 쪽 저장소는 패키지 밖에 열려 있지 않아 여기서 읽는다.
	 * 프록시(getReference)가 아니라 실제로 읽어서, 트랜잭션 밖에서 만드는 응답에서도 이름을 꺼낼 수 있다.
	 */
	@Query("select u from AppUser u where u.id = :userId")
	Optional<AppUser> findOperator(@Param("userId") long userId);

	/** 로봇 보고의 지시 ID 로 작업을 찾는다 */
	/** 지시의 작업 상태. 잠그기 전에 볼 것이 있는지 가린다 */
	@Query("select o.task.status from TaskOrder o where o.orderId = :orderId")
	Optional<TaskStatus> findTaskStatusByOrderId(@Param("orderId") String orderId);

	@Query("select o.task.id from TaskOrder o where o.orderId = :orderId")
	Optional<Long> findTaskIdByOrderId(@Param("orderId") String orderId);

	/** 같은 시각에 만든 작업도 순서가 바뀌지 않게 id 로 한 번 더 정렬한다 */
	Optional<Task> findFirstByRobotIdAndStatusOrderByCreatedAtAscIdAsc(String robotId, TaskStatus status);

	@Query("""
			select new com.a201.backend.task.SentOrder(o.orderId, o.task.robotId) from TaskOrder o
			where o.status = :status and o.sentAt <= :cutoff order by o.sentAt, o.id""")
	List<SentOrder> findOrdersSentBefore(@Param("status") OrderStatus status, @Param("cutoff") Instant cutoff);

	/**
	 * 살아 있는 지시인데 로봇이 끝냈다고 알린 때를 아직 남기지 않았는지 (통신 규격 6.4 끝 보고 누락).
	 * 보통은 끝 보고가 먼저 와서 이미 끝난 지시라, 잠그기 전에 남길 것이 있는지 가린다
	 */
	@Query("""
			select case when count(o) > 0 then true else false end from TaskOrder o
			where o.orderId = :orderId and o.status in :alive and o.finishSeenAt is null""")
	boolean existsAliveOrderWithoutFinishSeen(@Param("orderId") String orderId,
			@Param("alive") Collection<OrderStatus> alive);

	/**
	 * cutoff 이전에 로봇이 끝냈다고 알렸는데 끝 보고가 없고 아직 표시하지 않은 지시. 로봇이 맡고 있는 작업의 것만, 본 순서대로.
	 * 종료한 작업에는 로봇이 끝낸 지시가 살아 있는 채로 남을 수 있어(cancel 을 보내지 않음) 작업 상태로 거른다
	 */
	@Query("""
			select o.orderId from TaskOrder o
			where o.status in :alive and o.finishSeenAt <= :cutoff and o.resultOverdueAt is null
			and o.task.status in :inProgress order by o.finishSeenAt, o.id""")
	List<String> findOrderIdsAwaitingResultSince(@Param("alive") Collection<OrderStatus> alive,
			@Param("inProgress") Collection<TaskStatus> inProgress, @Param("cutoff") Instant cutoff);

	/** 즉시 명령 결과(actionStates)의 조작 id 로 작업을 찾는다 */
	@Query("select a.task.id from OperatorAction a where a.id = :id")
	Optional<Long> findTaskIdByOperatorActionId(@Param("id") long id);

	/** cutoff 이전에 보냈고 아직 결과가 없는 즉시 명령. 새 지시로 재개한 조작은 지시의 응답 없음으로 정리되므로 뺀다 */
	@Query("""
			select new com.a201.backend.task.SentInstantAction(a.id, a.task.robotId, a.action, a.source) from OperatorAction a
			where a.result = :result and a.orderId is null and a.requestedAt <= :cutoff order by a.requestedAt, a.id""")
	List<SentInstantAction> findInstantActionsSentBefore(@Param("result") OperatorActionResult result,
			@Param("cutoff") Instant cutoff);

	/** 검증 지표의 회차 (API 4.10, -154). 생성 시각이 [from, to) 인 작업을 생성 순서대로 */
	@Query("select t from Task t where t.createdAt >= :from and t.createdAt < :to order by t.createdAt, t.id")
	List<Task> findCreatedBetween(@Param("from") Instant from, @Param("to") Instant to);

	/** 상태를 바꿀 때 쓴다. 로봇 결과와 운영자 조작이 같은 작업을 동시에 바꾸지 않게 행을 잠근다. */
	@Lock(LockModeType.PESSIMISTIC_WRITE)
	@Query("select t from Task t where t.id = :id")
	Optional<Task> findByIdForUpdate(@Param("id") long id);

}

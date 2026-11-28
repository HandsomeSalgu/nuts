package com.a201.backend.anomaly;

import java.time.Clock;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.context.event.EventListener;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.a201.backend.equipment.EquipmentService;
import com.a201.backend.equipment.MeasurementSource;
import com.a201.backend.equipment.VibrationLevel;
import com.a201.backend.equipment.VibrationReceived;
import com.a201.backend.task.EquipmentIds;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskConflictException;
import com.a201.backend.task.TaskService;

/**
 * 이상 이벤트 받기와 목록 (API 7.1, 7.2).
 *
 * <p>받으면 이렇게 처리한다 (결과는 이벤트와 함께 저장하고, 같은 external_id 가 다시 오면 그대로 돌려준다).
 * <ol>
 * <li>CRITICAL 이 아니면 NO_TASK. 지금은 경고(CRITICAL)에서만 작업을 만든다 (A-5, 게이트웨이 제안).</li>
 * <li>그 설비의 끝나지 않은 이상 구간에서 이미 작업을 만들었으면 SUPPRESSED. 오탐으로 끝난 뒤에도 같은 이상으로
 * 다시 출동하지 않게 한다. 구간은 그 설비의 진동 요약이 모두 NORMAL 로 오면 끝난다 (E-3, 게이트웨이 Q-8 과 같은 규칙).</li>
 * <li>작업을 만든다 ({@link TaskService#create}). 끝나지 않은 작업이 있으면 EQUIPMENT_BUSY.</li>
 * </ol>
 * 작업 생성 규칙(상태 전이)은 바꾸지 않고 부르기만 한다.
 */
@Service
public class AnomalyEventService {

	private static final Logger log = LoggerFactory.getLogger(AnomalyEventService.class);

	/** 같은 시각에 감지한 이벤트도 순서가 바뀌지 않게 id 로 한 번 더 정렬한다 */
	private static final Sort NEWEST_FIRST = Sort.by(Sort.Direction.DESC, "detectedAt", "id");

	private final AnomalyEventRepository events;

	private final EquipmentService equipment;

	private final TaskService tasks;

	private final NamedParameterJdbcTemplate jdbc;

	private final ApplicationEventPublisher publisher;

	private final Clock clock;

	AnomalyEventService(AnomalyEventRepository events, EquipmentService equipment, TaskService tasks,
			NamedParameterJdbcTemplate jdbc, ApplicationEventPublisher publisher, Clock clock) {
		this.events = events;
		this.equipment = equipment;
		this.tasks = tasks;
		this.jdbc = jdbc;
		this.publisher = publisher;
		this.clock = clock;
	}

	/**
	 * 이상 이벤트를 받는다.
	 *
	 * @return created 가 false 면 같은 external_id 의 재전송이고, 처음 처리 결과를 그대로 담는다
	 * @throws com.a201.backend.equipment.EquipmentNotFoundException  등록되지 않은 설비
	 * @throws com.a201.backend.equipment.EquipmentConflictException 꺼진 설비
	 * @throws ExternalIdConflictException                        다른 설비의 이벤트와 external_id 가 같다
	 */
	@Transactional(noRollbackFor = TaskConflictException.class)
	public Received receive(String equipmentId, String externalId, VibrationLevel level, MeasurementSource source,
			Map<String, Object> detail, Instant detectedAt) {
		String id = EquipmentIds.normalize(equipmentId);
		AnomalyEvent existing = events.findByExternalId(externalId).orElse(null);
		if (existing != null) {
			if (!existing.getEquipmentId().equals(id)) {
				throw new ExternalIdConflictException(externalId);
			}
			return new Received(existing, taskIdOf(existing.getId()), false);
		}
		equipment.requireActive(id);
		AnomalyDisposition disposition;
		if (level != VibrationLevel.CRITICAL) {
			disposition = AnomalyDisposition.NO_TASK;
		}
		else if (events.existsByEquipmentIdAndClearedAtIsNullAndDisposition(id, AnomalyDisposition.TASK_CREATED)) {
			disposition = AnomalyDisposition.SUPPRESSED;
		}
		else {
			disposition = null;
		}
		// 작업이 이벤트를 가리키므로 이벤트를 먼저 저장한다. 결과가 정해지기 전에는 NO_TASK 로 둔다
		AnomalyEvent event = events.saveAndFlush(new AnomalyEvent(id, externalId, level, source, detail,
				disposition == null ? AnomalyDisposition.NO_TASK : disposition, detectedAt, clock.instant()));
		Long taskId = null;
		if (disposition == null) {
			try {
				Task task = tasks.create(id, event.getId());
				taskId = task.getId();
				event.decide(AnomalyDisposition.TASK_CREATED);
			}
			catch (TaskConflictException e) {
				if (e.reason() != TaskConflictException.Reason.EQUIPMENT_BUSY) {
					throw e;
				}
				// 미리 확인해서 막은 충돌이라 트랜잭션은 깨지지 않았다 (TaskService 의 충돌 처리)
				event.decide(AnomalyDisposition.EQUIPMENT_BUSY);
			}
		}
		log.info("이상 이벤트 {} 설비 {} 단계 {} → {} (작업 {})", externalId, id, level, event.getDisposition(), taskId);
		publisher.publishEvent(new AnomalyEventCreated(event.getId()));
		return new Received(event, taskId, true);
	}

	/**
	 * 이상 이벤트 목록 (API 7.2). 감지 시각이 늦은 것부터.
	 *
	 * @param from 감지 시각이 이 시각 이상. null 이면 제한 없음
	 * @param to   감지 시각이 이 시각 미만. null 이면 제한 없음
	 */
	@Transactional(readOnly = true)
	public Page<AnomalyEvent> search(String equipmentId, Instant from, Instant to, int page, int size) {
		List<Specification<AnomalyEvent>> conditions = new ArrayList<>();
		if (equipmentId != null) {
			String id = EquipmentIds.normalize(equipmentId);
			conditions.add((root, query, cb) -> cb.equal(root.get("equipmentId"), id));
		}
		if (from != null) {
			conditions.add((root, query, cb) -> cb.greaterThanOrEqualTo(root.get("detectedAt"), from));
		}
		if (to != null) {
			conditions.add((root, query, cb) -> cb.lessThan(root.get("detectedAt"), to));
		}
		return events.findAll(Specification.allOf(conditions), PageRequest.of(page, size, NEWEST_FIRST));
	}

	@Transactional(readOnly = true)
	public AnomalyEvent get(long eventId) {
		return events.findById(eventId).orElseThrow();
	}

	/** 이벤트 id → 그 이벤트로 만든 작업 id. 작업 쪽 연결(task.anomaly_event_id)로 찾는다 (API 7.2) */
	public Map<Long, Long> taskIds(Collection<Long> eventIds) {
		Map<Long, Long> result = new HashMap<>();
		if (eventIds.isEmpty()) {
			return result;
		}
		jdbc.query("SELECT anomaly_event_id, id FROM task WHERE anomaly_event_id IN (:ids)",
				new MapSqlParameterSource("ids", eventIds),
				row -> {
					result.put(row.getLong("anomaly_event_id"), row.getLong("id"));
				});
		return result;
	}

	private Long taskIdOf(long eventId) {
		return taskIds(List.of(eventId)).get(eventId);
	}

	/** 진동 요약이 모두 NORMAL 로 오면 그 설비의 이상 구간을 끝낸다 (E-3) */
	@EventListener
	@Transactional
	public void onVibration(VibrationReceived received) {
		if (!received.allNormal()) {
			return;
		}
		int cleared = events.clear(received.equipmentId(), received.measuredAt());
		if (cleared > 0) {
			log.info("설비 {} 이상 구간 끝 ({}건, {})", received.equipmentId(), cleared, received.measuredAt());
		}
	}

	/**
	 * @param taskId  이 이벤트로 만든 작업. 없으면 null
	 * @param created 새로 받았으면 true (201), 재전송이면 false (200)
	 */
	public record Received(AnomalyEvent event, Long taskId, boolean created) {

	}

	/** 커밋된 뒤 관제 화면에 anomaly.created 를 보낸다 ({@link AnomalyRelay}) */
	record AnomalyEventCreated(long eventId) {

	}

}

package com.a201.backend.metrics;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.stream.Collectors;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.a201.backend.equipment.MeasurementSource;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskRepository;

/**
 * 검증 지표 (NFR-01, API 4.10~4.12, -154). 측정 시작~끝 사이에 만든 작업을 회차로 본다 (ERD C-4 가 안).
 * 측정 시간에는 측정 외 작업을 만들지 않고, 회차 번호와 작업 ID 는 측정 기록지에서 맞춘다 (측정 주관 답, 2026-11-04).
 * 작업의 하위 목록을 읽으므로 표와 요약은 트랜잭션 안에서 만든다.
 */
@Service
public class MetricsService {

	private final TaskRepository tasks;

	private final InterventionRepository interventions;

	private final AnomalySourceRepository anomalySources;

	MetricsService(TaskRepository tasks, InterventionRepository interventions,
			AnomalySourceRepository anomalySources) {
		this.tasks = tasks;
		this.interventions = interventions;
		this.anomalySources = anomalySources;
	}

	/** 회차 표 CSV (API 4.10) */
	@Transactional(readOnly = true)
	public String trialsCsv(Instant from, Instant to) {
		return TrialCsv.trials(trials(from, to));
	}

	/** 단계 표 CSV (API 4.11) */
	@Transactional(readOnly = true)
	public String stepsCsv(Instant from, Instant to) {
		return TrialCsv.steps(trials(from, to));
	}

	/** 요약 (API 4.12) */
	@Transactional(readOnly = true)
	public TrialSummary summary(Instant from, Instant to) {
		return TrialSummary.of(trials(from, to));
	}

	private List<Trial> trials(Instant from, Instant to) {
		List<Task> found = tasks.findCreatedBetween(from, to);
		if (found.isEmpty()) {
			return List.of();
		}
		Map<Long, List<Intervention>> byTask = interventions
			.findByTaskIdInOrderById(found.stream().map(Task::getId).toList())
			.stream()
			.collect(Collectors.groupingBy(Intervention::getTaskId));
		Map<Long, MeasurementSource> sources = sources(found);
		return found.stream()
			.map(task -> new Trial(task, byTask.getOrDefault(task.getId(), List.of()),
					task.getAnomalyEventId() == null ? null : sources.get(task.getAnomalyEventId())))
			.toList();
	}

	/** 이상 이벤트 id → 데이터 출처. 직접 만든 작업(원인 이벤트 없음)은 들어가지 않는다 */
	private Map<Long, MeasurementSource> sources(List<Task> found) {
		List<Long> eventIds = found.stream().map(Task::getAnomalyEventId).filter(Objects::nonNull).toList();
		if (eventIds.isEmpty()) {
			return Map.of();
		}
		return anomalySources.findSources(eventIds)
			.stream()
			.collect(Collectors.toMap(AnomalySourceRepository.EventSource::getId,
					AnomalySourceRepository.EventSource::getSource));
	}

}

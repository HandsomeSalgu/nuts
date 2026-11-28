package com.a201.backend.equipment;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Service;

import com.a201.backend.control.ControlBroadcaster;
import com.a201.backend.equipment.VibrationLatest.Vibration;
import com.a201.backend.task.api.TaskResponse;

/**
 * 진동 요약 받기와 기록 조회 (API 6.4, 6.5).
 * 받을 때마다 서버 메모리의 최신값을 바꾸고 관제 화면에 equipment.vibration 을 보낸다 (API 10.2).
 */
@Service
public class VibrationService {

	/** 6.5 에서 범위를 주지 않았을 때 */
	public static final Duration DEFAULT_RANGE = Duration.ofMinutes(10);

	/** 6.5 에서 한 번에 볼 수 있는 가장 긴 범위 */
	public static final Duration MAX_RANGE = Duration.ofHours(1);

	static final String VIBRATION_MESSAGE = "equipment.vibration";

	private final EquipmentService equipment;

	private final VibrationRecords records;

	private final VibrationLatest latest;

	private final ControlBroadcaster broadcaster;

	private final ApplicationEventPublisher events;

	private final Clock clock;

	VibrationService(EquipmentService equipment, VibrationRecords records, VibrationLatest latest,
			ControlBroadcaster broadcaster, ApplicationEventPublisher events, Clock clock) {
		this.equipment = equipment;
		this.records = records;
		this.latest = latest;
		this.broadcaster = broadcaster;
		this.events = events;
		this.clock = clock;
	}

	/**
	 * 진동 요약 묶음을 받는다. 같은 (센서, 측정 시각)이 다시 오면 저장하지 않는다.
	 * 정상 샘플은 센서마다 10초에 1개만 저장하지만, 최신값과 관제 전송(samples 포함)은 거르기 전 값으로 한다.
	 *
	 * @param samples 비어 있지 않다 (요청 검사)
	 * @return 받은 개수. 걸러서 저장하지 않은 것도 센다 (API 6.4 accepted)
	 * @throws EquipmentNotFoundException  등록되지 않은 설비
	 * @throws EquipmentConflictException 꺼진 설비
	 */
	public int receive(String equipmentId, List<VibrationSample> samples) {
		String id = equipment.requireActive(equipmentId);
		Instant receivedAt = clock.instant();
		for (VibrationSample sample : samples) {
			if (latest.shouldStore(id, sample)) {
				records.insert(id, sample, receivedAt);
			}
		}
		Instant measuredAt = samples.stream()
			.map(VibrationSample::measuredAt)
			.max(Comparator.naturalOrder())
			.orElseThrow();
		VibrationLevel level = samples.stream()
			.map(VibrationSample::level)
			.filter(Objects::nonNull)
			.max(Comparator.naturalOrder())
			.orElse(null);
		latest.update(id, new Vibration(level, measuredAt));
		boolean allNormal = samples.stream().allMatch(sample -> sample.level() == VibrationLevel.NORMAL);
		events.publishEvent(new VibrationReceived(id, allNormal, measuredAt));
		List<VibrationPointView> points = samples.stream()
			.map(VibrationPoint::of)
			.map(VibrationPointView::from)
			.toList();
		broadcaster.send(VIBRATION_MESSAGE, new VibrationMessage(id, level, TaskResponse.kst(measuredAt), points));
		return samples.size();
	}

	/**
	 * 진동 기록 (API 6.5). 센서마다 점이 maxPoints 보다 많으면 범위를 같은 간격으로 나눠 구간마다 마지막 점 1개를 남긴다.
	 *
	 * @param sensorId null 이면 모든 센서
	 * @throws EquipmentNotFoundException 등록되지 않은 설비
	 */
	public List<VibrationPoint> history(String equipmentId, Instant from, Instant to, String sensorId,
			int maxPoints) {
		String id = equipment.get(equipmentId).getId();
		Map<String, List<VibrationPoint>> bySensor = new LinkedHashMap<>();
		for (VibrationPoint point : records.history(id, from, to, sensorId)) {
			bySensor.computeIfAbsent(point.sensorId(), s -> new ArrayList<>()).add(point);
		}
		List<VibrationPoint> result = new ArrayList<>();
		bySensor.values().forEach(points -> result.addAll(thin(points, from, to, maxPoints)));
		return result;
	}

	/** 범위를 maxPoints 개의 같은 간격 구간으로 나눠 구간마다 마지막 점을 남긴다. 점은 측정 시각 순이다 */
	static List<VibrationPoint> thin(List<VibrationPoint> points, Instant from, Instant to, int maxPoints) {
		if (points.size() <= maxPoints) {
			return points;
		}
		long span = Math.max(1, Duration.between(from, to).toMillis());
		List<VibrationPoint> kept = new ArrayList<>();
		long currentBucket = -1;
		for (VibrationPoint point : points) {
			long offset = Duration.between(from, point.measuredAt()).toMillis();
			long bucket = Math.min(maxPoints - 1, offset * maxPoints / span);
			if (bucket == currentBucket) {
				kept.set(kept.size() - 1, point);
			}
			else {
				kept.add(point);
				currentBucket = bucket;
			}
		}
		return kept;
	}

	/**
	 * API 10.2 equipment.vibration. 단계가 없으면(기준선 없음) level 이 null 이다.
	 *
	 * @param samples 이번에 받은 묶음을 받은 순서 그대로. 저장할 때 솎기 전 값이라 관제 그래프가 6.5 를 다시 읽지 않고 이어 붙인다
	 */
	public record VibrationMessage(String equipmentId, VibrationLevel level, OffsetDateTime measuredAt,
			List<VibrationPointView> samples) {

	}

}

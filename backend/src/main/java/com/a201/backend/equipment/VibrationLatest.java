package com.a201.backend.equipment;

import java.time.Duration;
import java.time.Instant;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;

import org.springframework.stereotype.Component;

/**
 * 서버 메모리에 두는 진동 값 (ERD 7장). 재시작하면 사라진다.
 * <ul>
 * <li>설비마다 가장 최근 판정 (API 6.1 vibration). 관제 카드가 DB 를 매번 읽지 않게 한다.</li>
 * <li>센서마다 마지막으로 저장한 정상 샘플의 시각. 정상 샘플을 10초에 1개만 저장한다 (C-1).</li>
 * </ul>
 */
@Component
public class VibrationLatest {

	/** 정상 단계 샘플은 센서마다 이 간격으로 1개만 저장한다 (C-1 나 안) */
	static final Duration NORMAL_STORE_INTERVAL = Duration.ofSeconds(10);

	private final Map<String, Vibration> latest = new ConcurrentHashMap<>();

	private final Map<String, Instant> lastStoredNormal = new ConcurrentHashMap<>();

	/** 받은 적이 없으면 비어 있다 */
	public Optional<Vibration> of(String equipmentId) {
		return Optional.ofNullable(latest.get(equipmentId));
	}

	/** 더 늦은 측정일 때만 바꾼다. 재전송된 옛 샘플이 최신값을 덮지 않게 한다 */
	void update(String equipmentId, Vibration vibration) {
		latest.merge(equipmentId, vibration,
				(old, now) -> now.measuredAt().isBefore(old.measuredAt()) ? old : now);
	}

	/**
	 * 이 샘플을 DB 에 저장할지. 주의·경고와 단계가 없는(기준선 없음) 샘플은 모두 저장하고,
	 * 정상 샘플은 같은 센서의 직전에 저장한 정상 샘플에서 10초가 지났을 때만 저장한다.
	 */
	boolean shouldStore(String equipmentId, VibrationSample sample) {
		if (sample.level() != VibrationLevel.NORMAL) {
			return true;
		}
		String key = equipmentId + "/" + sample.sensorId();
		boolean[] store = { false };
		lastStoredNormal.compute(key, (k, last) -> {
			if (last == null || !sample.measuredAt().isBefore(last.plus(NORMAL_STORE_INTERVAL))) {
				store[0] = true;
				return sample.measuredAt();
			}
			return last;
		});
		return store[0];
	}

	/**
	 * 설비의 가장 최근 판정 (API 6.1 vibration, 10장 equipment.vibration).
	 *
	 * @param level      가장 최근에 받은 묶음(한 등속 구간)에서 가장 심한 단계. 기준선이 없으면 null
	 * @param measuredAt 그 묶음의 가장 늦은 측정 시각
	 */
	public record Vibration(VibrationLevel level, Instant measuredAt) {

	}

}

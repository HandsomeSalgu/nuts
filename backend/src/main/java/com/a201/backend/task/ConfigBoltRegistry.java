package com.a201.backend.task;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.stereotype.Component;

/**
 * 설정(a201.bolts)에서 읽는 체결 볼트 표.
 * 설비 데이터의 작업 부위 표에 비트가 생기기 전까지 쓰는 임시 구현이다 (통신 규격 D-13).
 * ID 를 맵 키로 두면 Spring 이 키의 `_` 같은 글자를 지우므로, 설비·볼트·비트를 값으로 적는 목록으로 받는다.
 */
@Component
@EnableConfigurationProperties(ConfigBoltRegistry.Properties.class)
class ConfigBoltRegistry implements BoltRegistry {

	private final Map<String, List<Bolt>> boltsByEquipment = new LinkedHashMap<>();

	/**
	 * 설비·볼트 ID 형식이 틀리거나, 비트 ID 가 칼럼(task_bolt.bit_id)보다 길거나, 같은 볼트가 두 번 있으면 서버가 뜨지 않게 한다.
	 * 길이를 여기서 막지 않으면 그 설비의 작업을 만들 때마다 DB 오류가 난다.
	 */
	ConfigBoltRegistry(Properties properties) {
		Set<String> seen = new HashSet<>();
		for (Entry entry : properties.bolts() == null ? List.<Entry>of() : properties.bolts()) {
			String equipmentId = EquipmentIds.normalize(entry.equipmentId());
			String boltId = EquipmentIds.normalizeBoltId(entry.boltId());
			String bitId = blankToNull(entry.bitId());
			if (bitId != null && bitId.length() > TaskStepAttempt.BIT_ID_MAX_LENGTH) {
				throw new IllegalArgumentException(
						"비트 ID 는 " + TaskStepAttempt.BIT_ID_MAX_LENGTH + "자 이하여야 한다: " + bitId);
			}
			if (!seen.add(equipmentId + "/" + boltId)) {
				throw new IllegalStateException("체결 볼트 표에 같은 볼트가 두 번 있다: " + equipmentId + " " + boltId);
			}
			boltsByEquipment.computeIfAbsent(equipmentId, id -> new ArrayList<>()).add(new Bolt(boltId, bitId));
		}
	}

	@Override
	public List<Bolt> boltsOf(String equipmentId) {
		return List.copyOf(boltsByEquipment.getOrDefault(equipmentId, List.of()));
	}

	private static String blankToNull(String value) {
		return value == null || value.isBlank() ? null : value.strip();
	}

	/**
	 * @param bolts 체결 볼트 표 항목. 설정에 적은 순서를 지킨다
	 */
	@ConfigurationProperties("a201")
	record Properties(List<Entry> bolts) {

	}

	/**
	 * @param bitId 맞는 비트. 비어 있으면 표에 비트가 없는 볼트다
	 */
	record Entry(String equipmentId, String boltId, String bitId) {

	}

}

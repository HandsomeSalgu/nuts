package com.a201.backend.auth;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.regex.Pattern;

import org.springframework.boot.context.properties.ConfigurationProperties;

import com.a201.backend.task.EquipmentIds;

/**
 * 설비 장치 키 (API 9.2). 키 원문은 설비 게이트웨이만 갖고, 서버는 SHA-256 해시만 갖는다.
 * 키마다 설비 하나가 묶이고, 그 설비의 진동 요약(6.4)과 이상 이벤트(7.1)만 올릴 수 있다.
 *
 * @param equipmentKeys "설비ID:SHA-256 해시(16진수 64자),..." (.env 의 EQUIPMENT_DEVICE_KEYS). 비우면 장치 키를 받지 않는다
 */
@ConfigurationProperties("a201.device-keys")
record DeviceKeys(String equipmentKeys) {

	private static final Pattern SHA256_HEX = Pattern.compile("[0-9a-f]{64}");

	/**
	 * 해시 → 설비 ID. 형식이 틀리거나 같은 해시가 두 번 있으면 서버가 뜨지 않게 한다.
	 * 틀린 채로 뜨면 게이트웨이가 계속 401 을 받고도 이유를 알 수 없다.
	 */
	Map<String, String> byHash() {
		Map<String, String> keys = new LinkedHashMap<>();
		if (equipmentKeys == null || equipmentKeys.isBlank()) {
			return keys;
		}
		for (String entry : equipmentKeys.split(",")) {
			String[] parts = entry.strip().split(":", 2);
			if (parts.length != 2) {
				throw new IllegalArgumentException("EQUIPMENT_DEVICE_KEYS 항목은 설비ID:해시 형식이다: " + entry.strip());
			}
			String equipmentId = EquipmentIds.normalize(parts[0]);
			String hash = parts[1].strip().toLowerCase(Locale.ROOT);
			if (!SHA256_HEX.matcher(hash).matches()) {
				throw new IllegalArgumentException(
						"EQUIPMENT_DEVICE_KEYS 의 " + equipmentId + " 해시가 SHA-256 16진수 64자가 아니다");
			}
			if (keys.putIfAbsent(hash, equipmentId) != null) {
				throw new IllegalArgumentException("EQUIPMENT_DEVICE_KEYS 에 같은 키가 두 번 있다: " + equipmentId);
			}
		}
		return Map.copyOf(keys);
	}

	/** 키 원문의 SHA-256 (16진수 소문자). .env 에 넣을 값을 만들 때와 같다: printf '%s' 키 | sha256sum */
	static String hash(String key) {
		try {
			byte[] digest = MessageDigest.getInstance("SHA-256").digest(key.getBytes(StandardCharsets.UTF_8));
			return HexFormat.of().formatHex(digest);
		}
		catch (NoSuchAlgorithmException e) {
			throw new IllegalStateException(e);
		}
	}

	/** 키에 묶인 설비 ID. 모르는 키면 비어 있다 */
	static Optional<String> equipmentOf(Map<String, String> byHash, String key) {
		String hash = hash(key);
		// 해시끼리 비교하므로 맵 조회의 시간 차이로 키 원문을 알아낼 수 없다
		return Optional.ofNullable(byHash.get(hash));
	}

}

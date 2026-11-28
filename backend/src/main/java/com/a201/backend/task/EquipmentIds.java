package com.a201.backend.task;

import java.util.Locale;
import java.util.regex.Pattern;

/**
 * 설비·볼트 ID 규칙 (통신 규격 2장). 앞뒤 공백을 지우고 소문자로 바꾼 뒤 형식을 확인한다 (예: eq-lin-01, eq-lin-01-b01).
 * 같은 설비·볼트가 대소문자·공백 차이로 다른 것처럼 보이지 않게 한다.
 * 등록된 설비인지는 설비 데이터가 생기면 확인한다.
 */
public final class EquipmentIds {

	static final int MAX_LENGTH = 50;

	private static final Pattern FORMAT = Pattern.compile("[a-z0-9][a-z0-9_-]*");

	private EquipmentIds() {
	}

	public static String normalize(String raw) {
		String id = canonical(raw);
		if (id == null) {
			throw new InvalidEquipmentIdException(raw);
		}
		return id;
	}

	/** 볼트 ID 도 설비 ID 와 같은 규칙이다. 형식이 맞지 않으면 IllegalArgumentException */
	public static String normalizeBoltId(String raw) {
		String id = canonical(raw);
		if (id == null) {
			throw new IllegalArgumentException("볼트 ID 형식이 맞지 않다 (영문 소문자·숫자·-·_, 50자 이하): " + raw);
		}
		return id;
	}

	/** 정규화한 ID. 형식이 맞지 않으면 null */
	private static String canonical(String raw) {
		String id = raw == null ? "" : raw.strip().toLowerCase(Locale.ROOT);
		if (id.length() > MAX_LENGTH || !FORMAT.matcher(id).matches()) {
			return null;
		}
		return id;
	}

}

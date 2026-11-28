package com.a201.backend.task;

/**
 * 로봇이 보낸 문자열을 칼럼 길이에 맞춰 자른다.
 * 길다고 DB 오류를 내면 그 보고 전체가 롤백되어, 실패 보고라면 작업이 멈추지 않는다.
 */
public final class Texts {

	private Texts() {
	}

	public static String truncate(String text, int maxLength) {
		if (text == null || text.length() <= maxLength) {
			return text;
		}
		return text.substring(0, maxLength);
	}

}

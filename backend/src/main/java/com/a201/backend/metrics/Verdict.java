package com.a201.backend.metrics;

/** 검증 회차의 판정 (ERD 6장 NFR-01 측정). 저장하지 않고 내려받을 때 계산한다. */
public enum Verdict {

	/** NFR-01 "10회 중 8회 이상"에 세는 것은 이것뿐이다 */
	SUCCESS("성공"),
	/** 끝까지 해냈고 결과도 통과지만 사람 개입이 있었다. NFR-01 성공률에 넣지 않는다 */
	PARTIAL("부분성공"),
	FAILURE("실패"),
	/** 결과 확인 전이거나 작업이 끝나지 않았다 */
	PENDING("판정 대기");

	private final String label;

	Verdict(String label) {
		this.label = label;
	}

	public String label() {
		return label;
	}

}

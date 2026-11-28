package com.a201.backend.anomaly;

/** 같은 external_id 의 이벤트가 다른 설비로 이미 있다. 게이트웨이마다 UUID 를 만들므로 정상이면 일어나지 않는다 */
public class ExternalIdConflictException extends RuntimeException {

	public ExternalIdConflictException(String externalId) {
		super("external_id " + externalId + " 는 다른 설비의 이상 이벤트로 이미 받았다");
	}

}

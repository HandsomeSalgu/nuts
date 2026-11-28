package com.a201.backend.task;

import java.util.List;

/** 체결 볼트 표: 설비의 볼트와 맞는 비트 (통신 규격 5.6). 서버 DB 가 원본이고 로봇은 사본을 쓴다. */
public interface BoltRegistry {

	/** 설비의 볼트. 등록한 순서다. 모르는 설비면 빈 목록 */
	List<Bolt> boltsOf(String equipmentId);

	/**
	 * @param bitId 맞는 비트. 표에 없으면 null
	 */
	record Bolt(String boltId, String bitId) {

	}

}

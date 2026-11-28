package com.a201.backend.task;

/** 로봇의 볼트 1차 판정 (통신 규격 5.7). 실제 문제인지는 서버가 정한다. */
public enum RobotVerdict {

	OK,
	LOOSE_SUSPECTED,
	UNKNOWN

}

package com.a201.backend.metrics;

/** 단계와 단계 번호가 맞지 않거나, 작업에 없는 단계 번호다. 400 이다 */
public class InvalidInterventionException extends IllegalArgumentException {

	public InvalidInterventionException(String message) {
		super(message);
	}

}

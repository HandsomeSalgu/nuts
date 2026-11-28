package com.a201.backend.auth;

/** 운영자 역할 (API 9.1). ADMIN 은 운영자가 할 수 있는 것에 설비 관리(6.3)와 계정 관리(9.4)를 더한다. */
public enum Role {

	OPERATOR,
	ADMIN;

	/** Spring Security 권한 이름 (hasRole("ADMIN") 과 맞춘다) */
	public String authority() {
		return "ROLE_" + name();
	}

}

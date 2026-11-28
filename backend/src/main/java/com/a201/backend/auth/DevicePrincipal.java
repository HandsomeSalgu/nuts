package com.a201.backend.auth;

import java.util.List;

import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.authority.SimpleGrantedAuthority;

/**
 * 장치 키로 들어온 설비 게이트웨이 (API 9.2). 요청마다 키로 확인하고 세션을 만들지 않는다.
 *
 * @param equipmentId 키에 묶인 설비. 이 설비의 보고만 올릴 수 있다
 */
public record DevicePrincipal(String equipmentId) {

	/** Spring Security 권한 이름. hasRole("DEVICE") 와 맞춘다 */
	public static final String ROLE = "DEVICE";

	static final List<GrantedAuthority> AUTHORITIES = List.of(new SimpleGrantedAuthority("ROLE_" + ROLE));

	/** 이 장치가 그 설비의 보고를 올릴 수 있는지. 설비 ID 는 정규화한 값으로 비교한다 */
	public boolean owns(String equipmentId) {
		return this.equipmentId.equals(equipmentId);
	}

}

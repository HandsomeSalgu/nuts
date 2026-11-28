package com.a201.backend.auth;

import java.io.Serializable;
import java.util.Collection;
import java.util.List;
import java.util.Map;

import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.oauth2.core.user.OAuth2User;

/**
 * 로그인한 운영자. 세션에 남고, 요청마다 DB 에서 다시 읽은 값으로 바꾼다 ({@link AccountRefreshFilter}).
 * GitLab 로그인 결과로도 쓰여서 OAuth2User 를 구현한다. GitLab 이 준 다른 값과 토큰은 들고 있지 않는다.
 */
public record OperatorPrincipal(long userId, String gitlabUsername, String displayName, Role role)
		implements OAuth2User, Serializable {

	public static OperatorPrincipal of(AppUser user) {
		return new OperatorPrincipal(user.getId(), user.getGitlabUsername(), user.getDisplayName(), user.getRole());
	}

	@Override
	public String getName() {
		return String.valueOf(userId);
	}

	@Override
	public Map<String, Object> getAttributes() {
		return Map.of();
	}

	@Override
	public Collection<? extends GrantedAuthority> getAuthorities() {
		return List.of(new SimpleGrantedAuthority(role.authority()));
	}

}

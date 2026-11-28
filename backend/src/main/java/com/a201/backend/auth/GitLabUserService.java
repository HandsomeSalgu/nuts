package com.a201.backend.auth;

import org.springframework.security.oauth2.client.userinfo.DefaultOAuth2UserService;
import org.springframework.security.oauth2.client.userinfo.OAuth2UserRequest;
import org.springframework.security.oauth2.client.userinfo.OAuth2UserService;
import org.springframework.security.oauth2.core.OAuth2AuthenticationException;
import org.springframework.security.oauth2.core.OAuth2Error;
import org.springframework.security.oauth2.core.user.OAuth2User;

/**
 * GitLab 사용자 정보(GET /api/v4/user)로 등록된 계정을 찾는다 (API 9.1).
 * 로그인할 수 없으면 실패 주소의 error 값이 될 코드를 OAuth2Error 에 담아 던진다.
 */
final class GitLabUserService implements OAuth2UserService<OAuth2UserRequest, OAuth2User> {

	/** 등록 계정 문제가 아니라 GitLab 과 주고받다 실패했다 */
	static final String GITLAB_ERROR = "GITLAB_ERROR";

	private final OAuth2UserService<OAuth2UserRequest, OAuth2User> gitlab = new DefaultOAuth2UserService();

	private final UserService users;

	GitLabUserService(UserService users) {
		this.users = users;
	}

	@Override
	public OAuth2User loadUser(OAuth2UserRequest request) {
		OAuth2User gitlabUser = gitlab.loadUser(request);
		Object id = gitlabUser.getAttribute("id");
		Object username = gitlabUser.getAttribute("username");
		if (!(id instanceof Number number) || !(username instanceof String name)) {
			throw new OAuth2AuthenticationException(
					new OAuth2Error(GITLAB_ERROR, "GitLab 사용자 정보에 id·username 이 없다", null));
		}
		try {
			return OperatorPrincipal.of(users.loginWithGitLab(number.longValue(), name));
		}
		catch (LoginRejectedException e) {
			throw new OAuth2AuthenticationException(new OAuth2Error(e.reason().name(), e.getMessage(), null));
		}
	}

}

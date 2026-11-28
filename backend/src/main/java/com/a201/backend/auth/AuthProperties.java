package com.a201.backend.auth;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.util.StringUtils;

/**
 * 운영자 로그인 설정 (API 9.1).
 *
 * @param devLogin                   개발용 로그인(POST /api/auth/dev-login)을 켠다. 로컬·테스트에서만 켠다
 * @param initialAdminGitlabUsername 활성 관리자가 없을 때 관리자로 만들 GitLab username. 비우면 만들지 않는다
 * @param successUrl                 GitLab 로그인 뒤 돌아갈 화면 주소
 * @param failureUrl                 GitLab 로그인 실패 때 돌아갈 화면 주소. 뒤에 ?error=이유 를 붙인다
 * @param cookiePath                 세션·CSRF 쿠키 경로. dev 는 운영과 같은 도메인의 /dev 아래라 /dev 로 둔다
 * @param cookieSecure               쿠키에 Secure 를 붙인다. http 로 붙는 테스트에서만 끈다
 */
@ConfigurationProperties("a201.auth")
record AuthProperties(boolean devLogin, String initialAdminGitlabUsername, String successUrl, String failureUrl,
		String cookiePath, boolean cookieSecure, GitLab gitlab) {

	/**
	 * GitLab OAuth 앱. GitLab 사용자 설정의 Applications 에서 read_user 로 만든다.
	 *
	 * @param baseUrl     GitLab 주소
	 * @param clientId    비어 있으면 GitLab 로그인을 끈다 (로컬 개발)
	 * @param redirectUri GitLab 앱에 등록한 주소. 비우면 요청 주소로 만든다. dev 는 Caddy 가 /dev 를 떼고 넘기므로 직접 적어야 한다
	 */
	record GitLab(String baseUrl, String clientId, String clientSecret, String redirectUri) {

		boolean enabled() {
			return StringUtils.hasText(clientId);
		}

	}

}

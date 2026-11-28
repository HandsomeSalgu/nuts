package com.a201.backend;

import static org.assertj.core.api.Assertions.assertThat;

import java.net.CookieManager;
import java.net.CookiePolicy;
import java.net.HttpCookie;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.stream.Collectors;

import org.springframework.jdbc.core.JdbcTemplate;

/**
 * 테스트용 로그인 (API 9.1). 개발용 로그인(POST /api/auth/dev-login)으로 세션 쿠키를 받은 HttpClient 를 만든다.
 * 테스트 설정(src/test/resources/config/application.yml)이 컨텍스트마다 {@link #ADMIN} 을 관리자로 만든다.
 */
public final class TestLogin {

	/** 테스트 컨텍스트의 초기 관리자 (a201.auth.initial-admin-gitlab-username) */
	public static final String ADMIN = "test-admin";

	/** 상태를 바꾸는 요청에 CSRF 토큰을 담는 헤더 (API 9.1) */
	public static final String CSRF_HEADER = "X-XSRF-TOKEN";

	public static final String CSRF_COOKIE = "XSRF-TOKEN";

	private TestLogin() {
	}

	/** {@link #ADMIN} 계정의 id. 서비스를 바로 부르는 테스트가 "누가 했는지"로 넘긴다 */
	public static long adminId(JdbcTemplate jdbc) {
		return jdbc.queryForObject("SELECT id FROM app_user WHERE gitlab_username = ?", Long.class, ADMIN);
	}

	/** 받은 쿠키를 다음 요청에 붙이는 클라이언트. 로그인하지 않은 상태다 */
	public static HttpClient client() {
		return HttpClient.newBuilder().cookieHandler(new CookieManager(null, CookiePolicy.ACCEPT_ALL)).build();
	}

	/** 초기 관리자로 로그인한 클라이언트 */
	public static HttpClient loggedIn(int port) throws Exception {
		return loggedIn(port, ADMIN);
	}

	public static HttpClient loggedIn(int port, String gitlabUsername) throws Exception {
		HttpClient http = client();
		HttpResponse<String> response = devLogin(http, port, gitlabUsername);
		assertThat(response.statusCode()).as("개발용 로그인 %s: %s", gitlabUsername, response.body()).isEqualTo(200);
		return http;
	}

	public static HttpResponse<String> devLogin(HttpClient http, int port, String gitlabUsername) throws Exception {
		return http.send(HttpRequest.newBuilder(URI.create("http://localhost:" + port + "/api/auth/dev-login"))
			.header("Content-Type", "application/json")
			.POST(HttpRequest.BodyPublishers.ofString("{\"gitlab_username\":\"" + gitlabUsername + "\"}"))
			.build(), HttpResponse.BodyHandlers.ofString());
	}

	/** 마지막으로 받은 XSRF-TOKEN 쿠키 값. 없으면 빈 문자열 */
	public static String csrf(HttpClient http) {
		return cookies(http).getCookieStore()
			.getCookies()
			.stream()
			.filter(cookie -> cookie.getName().equals(CSRF_COOKIE))
			.map(HttpCookie::getValue)
			.findFirst()
			.orElse("");
	}

	/** 이 클라이언트의 쿠키를 Cookie 헤더 값으로. WebSocket 연결에 붙인다 */
	public static String cookieHeader(HttpClient http) {
		return cookies(http).getCookieStore()
			.getCookies()
			.stream()
			.map(cookie -> cookie.getName() + "=" + cookie.getValue())
			.collect(Collectors.joining("; "));
	}

	private static CookieManager cookies(HttpClient http) {
		return (CookieManager) http.cookieHandler().orElseThrow();
	}

}

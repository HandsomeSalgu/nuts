package com.a201.backend.auth;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicLong;

import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.web.util.UriComponents;
import org.springframework.web.util.UriComponentsBuilder;

import com.a201.backend.TestLogin;
import com.a201.backend.TestcontainersConfiguration;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * GitLab OAuth 로그인 (API 9.1, A-20). 실제 GitLab 대신 JDK HttpServer 로 만든 가짜 GitLab 을 쓴다.
 * 가짜 GitLab 은 어떤 code 를 받아도 토큰을 주고, 사용자 정보는 {@link #gitlabId}·{@link #gitlabUsername} 을 돌려준다.
 */
@Import(TestcontainersConfiguration.class)
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT,
		properties = { "a201.auth.gitlab.client-id=test-client", "a201.auth.gitlab.client-secret=test-secret",
				"a201.auth.success-url=/after-login", "a201.auth.failure-url=/login" })
class GitLabLoginTests {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private static final AtomicLong IDS = new AtomicLong(System.nanoTime() % 1_000_000_000L);

	private static final HttpServer GITLAB = fakeGitLab();

	/** 가짜 GitLab 이 다음 로그인에 돌려줄 사용자 */
	private static volatile long gitlabId;

	private static volatile String gitlabUsername;

	@Value("${local.server.port}")
	int port;

	@Autowired
	UserService users;

	@DynamicPropertySource
	static void gitlab(DynamicPropertyRegistry registry) {
		registry.add("a201.auth.gitlab.base-url", () -> "http://" + GITLAB.getAddress().getAddress().getHostAddress() + ":" + GITLAB.getAddress().getPort());
	}

	@AfterAll
	static void stopGitLab() {
		GITLAB.stop(0);
	}

	@Test
	void loginStartsAtGitLabWithReadUserScope() throws Exception {
		HttpResponse<String> response = TestLogin.client().send(get("/api/auth/oauth2/authorization/gitlab"),
				HttpResponse.BodyHandlers.ofString());

		assertThat(response.statusCode()).isEqualTo(302);
		UriComponents location = UriComponentsBuilder.fromUriString(location(response)).build();
		assertThat(location.getPath()).isEqualTo("/oauth/authorize");
		assertThat(location.getQueryParams().getFirst("client_id")).isEqualTo("test-client");
		assertThat(location.getQueryParams().getFirst("scope")).isEqualTo("read_user");
		assertThat(decode(location.getQueryParams().getFirst("redirect_uri")))
			.isEqualTo("http://localhost:" + port + "/api/auth/oauth2/code/gitlab");
	}

	@Test
	void registeredAccountLogsInAndLinksGitLabId() throws Exception {
		String username = newUsername();
		AppUser registered = users.register(username, "운영자", Role.OPERATOR);
		long id = IDS.incrementAndGet();
		HttpClient http = TestLogin.client();

		// GitLab 이 대문자를 섞어 보내도 같은 계정이다
		String redirect = loginAs(http, id, username.toUpperCase());

		assertThat(redirect).isEqualTo("/after-login");
		JsonNode me = JSON.readTree(http.send(get("/api/auth/me"), HttpResponse.BodyHandlers.ofString()).body());
		assertThat(me.get("id").asLong()).isEqualTo(registered.getId());
		assertThat(me.get("gitlab_username").asString()).isEqualTo(username);
		assertThat(me.get("role").asString()).isEqualTo("OPERATOR");
		assertThat(users.list()).filteredOn(user -> user.getId().equals(registered.getId()))
			.singleElement()
			.extracting(AppUser::getGitlabUserId)
			.isEqualTo(id);
	}

	@Test
	void unregisteredAccountIsSentBackWithReason() throws Exception {
		String redirect = loginAs(TestLogin.client(), IDS.incrementAndGet(), newUsername());

		assertThat(redirect).isEqualTo("/login?error=NOT_REGISTERED");
	}

	@Test
	void disabledAccountIsSentBackWithReason() throws Exception {
		String username = newUsername();
		AppUser user = users.register(username, "운영자", Role.OPERATOR);
		users.update(user.getId(), null, null, false);

		String redirect = loginAs(TestLogin.client(), IDS.incrementAndGet(), username);

		assertThat(redirect).isEqualTo("/login?error=ACCOUNT_DISABLED");
	}

	@Test
	void deniedConsentIsGitLabError() throws Exception {
		HttpClient http = TestLogin.client();
		String state = startLogin(http);

		HttpResponse<String> callback = http.send(
				get("/api/auth/oauth2/code/gitlab?error=access_denied&state=" + state),
				HttpResponse.BodyHandlers.ofString());

		assertThat(callback.statusCode()).isEqualTo(302);
		assertThat(redirectPath(callback)).isEqualTo("/login?error=GITLAB_ERROR");
	}

	@Test
	void linkedAccountFollowsUsernameChangeAndRejectsOthersWithOldName() throws Exception {
		String oldName = newUsername();
		AppUser user = users.register(oldName, "운영자", Role.OPERATOR);
		long id = IDS.incrementAndGet();
		loginAs(TestLogin.client(), id, oldName);

		// 같은 GitLab 사용자가 username 을 바꿨다
		String newName = newUsername();
		assertThat(loginAs(TestLogin.client(), id, newName)).isEqualTo("/after-login");
		assertThat(users.activeAccount(user.getId())).get().extracting(AppUser::getGitlabUsername).isEqualTo(newName);

		// 다른 GitLab 사용자는 번호가 묶인 계정의 username 으로 들어올 수 없다
		assertThat(loginAs(TestLogin.client(), IDS.incrementAndGet(), newName))
			.isEqualTo("/login?error=NOT_REGISTERED");
	}

	@Test
	void sameUsernameCannotBeRegisteredTwice() {
		// 대소문자·앞뒤 공백만 다른 username 도 같은 GitLab 계정이다
		String username = newUsername();
		users.register(username, "운영자", Role.OPERATOR);

		assertThatThrownBy(() -> users.register(" " + username.toUpperCase(), "다른 이름", Role.ADMIN))
			.isInstanceOf(UserConflictException.class);
	}

	/** 가짜 GitLab 이 이 사용자를 돌려주게 하고 로그인한다. 돌아간 주소의 경로와 쿼리를 준다 */
	private String loginAs(HttpClient http, long id, String username) throws Exception {
		gitlabId = id;
		gitlabUsername = username;
		String state = startLogin(http);
		HttpResponse<String> callback = http.send(get("/api/auth/oauth2/code/gitlab?code=test-code&state=" + state),
				HttpResponse.BodyHandlers.ofString());
		assertThat(callback.statusCode()).as(callback.body()).isEqualTo(302);
		return redirectPath(callback);
	}

	/** 로그인을 시작하고 GitLab 으로 보낸 state 를 준다 (세션 쿠키는 http 에 남는다) */
	private String startLogin(HttpClient http) throws Exception {
		HttpResponse<String> start = http.send(get("/api/auth/oauth2/authorization/gitlab"),
				HttpResponse.BodyHandlers.ofString());
		assertThat(start.statusCode()).isEqualTo(302);
		return UriComponentsBuilder.fromUriString(location(start)).build().getQueryParams().getFirst("state");
	}

	private HttpRequest get(String path) {
		return HttpRequest.newBuilder(URI.create("http://localhost:" + port + path)).GET().build();
	}

	private static String location(HttpResponse<?> response) {
		return response.headers().firstValue("Location").orElseThrow();
	}

	/** Tomcat 은 Location 을 절대 주소로 바꿔 보낸다. 경로와 쿼리만 본다 */
	private static String redirectPath(HttpResponse<?> response) {
		URI uri = URI.create(location(response));
		return uri.getRawQuery() == null ? uri.getRawPath() : uri.getRawPath() + "?" + uri.getRawQuery();
	}

	private static String decode(String value) {
		return java.net.URLDecoder.decode(value, StandardCharsets.UTF_8);
	}

	private static String newUsername() {
		return "gl-" + UUID.randomUUID().toString().substring(0, 8);
	}

	/**
	 * 루프백 주소에 바로 연다. 이 PC(Windows)에서는 소켓 열기가 가끔 Bad address(WinError 10014)로 실패해 몇 번 다시 해 본다.
	 */
	private static HttpServer fakeGitLab() {
		IOException last = null;
		for (int attempt = 0; attempt < 5; attempt++) {
			try {
				return startFakeGitLab();
			}
			catch (IOException e) {
				last = e;
			}
		}
		throw new IllegalStateException(last);
	}

	private static HttpServer startFakeGitLab() throws IOException {
		HttpServer server = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
		server.createContext("/oauth/token", exchange -> respond(exchange,
				"{\"access_token\":\"test-token\",\"token_type\":\"Bearer\",\"expires_in\":7200,\"scope\":\"read_user\"}"));
		server.createContext("/api/v4/user", exchange -> respond(exchange,
				"{\"id\":" + gitlabId + ",\"username\":\"" + gitlabUsername + "\",\"name\":\"테스트\"}"));
		server.start();
		return server;
	}

	private static void respond(HttpExchange exchange, String json) throws IOException {
		exchange.getRequestBody().readAllBytes();
		byte[] body = json.getBytes(StandardCharsets.UTF_8);
		exchange.getResponseHeaders().add("Content-Type", "application/json");
		exchange.sendResponseHeaders(200, body.length);
		exchange.getResponseBody().write(body);
		exchange.close();
	}

}

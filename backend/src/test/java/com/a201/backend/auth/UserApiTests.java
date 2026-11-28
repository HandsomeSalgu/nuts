package com.a201.backend.auth;

import static org.assertj.core.api.Assertions.assertThat;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.UUID;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.context.annotation.Import;

import com.a201.backend.TestLogin;
import com.a201.backend.TestcontainersConfiguration;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 운영자 로그인(API 9.1)과 계정 관리(API 9.4). GitLab 로그인은 {@link GitLabLoginTests}.
 * 같은 DB 를 쓰는 다른 테스트와 겹치지 않게 계정 username 에 무작위 값을 붙인다.
 */
@Import(TestcontainersConfiguration.class)
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
class UserApiTests {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	@Value("${local.server.port}")
	int port;

	/** 초기 관리자로 로그인한 클라이언트 */
	private HttpClient admin;

	@BeforeEach
	void login() throws Exception {
		admin = TestLogin.loggedIn(port);
	}

	@Test
	void meShowsLoggedInAccount() throws Exception {
		HttpResponse<String> response = send(admin, "GET", "/api/auth/me", null);

		assertThat(response.statusCode()).isEqualTo(200);
		JsonNode body = JSON.readTree(response.body());
		assertThat(body.get("id").asLong()).isPositive();
		assertThat(body.get("gitlab_username").asString()).isEqualTo(TestLogin.ADMIN);
		assertThat(body.get("role").asString()).isEqualTo("ADMIN");
	}

	@Test
	void notLoggedInIsUnauthorizedProblem() throws Exception {
		HttpClient anonymous = TestLogin.client();

		assertProblem(send(anonymous, "GET", "/api/auth/me", null), 401, "UNAUTHENTICATED");
		assertProblem(send(anonymous, "GET", "/api/tasks", null), 401, "UNAUTHENTICATED");
	}

	@Test
	void healthAndBusyAreOpenWithoutLogin() throws Exception {
		HttpClient anonymous = TestLogin.client();

		assertThat(send(anonymous, "GET", "/health", null).statusCode()).isEqualTo(200);
		// 배포 파이프라인. 장치 키(API 9.2)가 생기기 전까지 열어 둔다
		assertThat(send(anonymous, "GET", "/api/robots/mm-01/busy", null).statusCode()).isEqualTo(200);
	}

	@Test
	void changingRequestWithoutCsrfTokenIsForbidden() throws Exception {
		HttpResponse<String> response = admin.send(HttpRequest.newBuilder(uri("/api/users"))
			.header("Content-Type", "application/json")
			.POST(HttpRequest.BodyPublishers.ofString(createBody(newUsername(), "OPERATOR")))
			.build(), HttpResponse.BodyHandlers.ofString());

		JsonNode body = assertProblem(response, 403, "FORBIDDEN");
		assertThat(body.get("detail").asString()).contains("CSRF");
	}

	@Test
	void devLoginRejectsUnknownAccount() throws Exception {
		HttpResponse<String> response = TestLogin.devLogin(TestLogin.client(), port, newUsername());

		assertProblem(response, 401, "UNAUTHENTICATED");
	}

	@Test
	void adminRegistersOperatorWhoCanLogIn() throws Exception {
		String username = newUsername();

		HttpResponse<String> created = send(admin, "POST", "/api/users",
				"{\"gitlab_username\":\"  " + username.toUpperCase() + " \",\"display_name\":\"운영자\",\"role\":\"OPERATOR\"}");

		assertThat(created.statusCode()).isEqualTo(201);
		JsonNode body = JSON.readTree(created.body());
		long id = body.get("id").asLong();
		assertThat(created.headers().firstValue("Location")).hasValue("/api/users/" + id);
		// 앞뒤 공백을 지우고 소문자로 저장한다
		assertThat(body.get("gitlab_username").asString()).isEqualTo(username);
		assertThat(body.get("display_name").asString()).isEqualTo("운영자");
		assertThat(body.get("role").asString()).isEqualTo("OPERATOR");
		assertThat(body.get("enabled").asBoolean()).isTrue();
		assertThat(body.get("gitlab_linked").asBoolean()).isFalse();
		assertThat(body.get("created_at").asString()).endsWith("+09:00");

		HttpClient operator = TestLogin.loggedIn(port, username);
		JsonNode me = JSON.readTree(send(operator, "GET", "/api/auth/me", null).body());
		assertThat(me.get("id").asLong()).isEqualTo(id);
		assertThat(me.get("role").asString()).isEqualTo("OPERATOR");

		JsonNode list = JSON.readTree(send(admin, "GET", "/api/users", null).body());
		assertThat(list.get("items").valueStream().map(item -> item.get("id").asLong())).contains(id);
	}

	@Test
	void operatorCannotManageAccountsButCanUseOperatorApi() throws Exception {
		HttpClient operator = TestLogin.loggedIn(port, register(newUsername(), "OPERATOR"));

		assertProblem(send(operator, "GET", "/api/users", null), 403, "FORBIDDEN");
		assertProblem(send(operator, "POST", "/api/users", createBody(newUsername(), "ADMIN")), 403, "FORBIDDEN");
		assertThat(send(operator, "GET", "/api/tasks?size=1", null).statusCode()).isEqualTo(200);
	}

	@Test
	void sameUsernameIsConflict() throws Exception {
		String username = register(newUsername(), "OPERATOR");

		HttpResponse<String> response = send(admin, "POST", "/api/users", createBody(username.toUpperCase(), "OPERATOR"));

		assertProblem(response, 409, "GITLAB_USERNAME_TAKEN");
	}

	@Test
	void invalidRegistrationIsBadRequest() throws Exception {
		assertProblem(send(admin, "POST", "/api/users", createBody("bad name!", "OPERATOR")), 400, "INVALID_REQUEST");
		assertProblem(send(admin, "POST", "/api/users", createBody(newUsername(), "OWNER")), 400, "INVALID_REQUEST");
		assertProblem(send(admin, "POST", "/api/users", "{\"gitlab_username\":\"" + newUsername() + "\",\"role\":\"OPERATOR\"}"),
				400, "INVALID_REQUEST");
	}

	@Test
	void patchChangesOnlyGivenFields() throws Exception {
		long id = idOf(register(newUsername(), "OPERATOR"));

		JsonNode renamed = JSON.readTree(send(admin, "PATCH", "/api/users/" + id, "{\"display_name\":\"새 이름\"}").body());
		assertThat(renamed.get("display_name").asString()).isEqualTo("새 이름");
		assertThat(renamed.get("role").asString()).isEqualTo("OPERATOR");
		assertThat(renamed.get("enabled").asBoolean()).isTrue();

		HttpResponse<String> unchanged = send(admin, "PATCH", "/api/users/" + id, "{\"role\":null}");
		assertThat(unchanged.statusCode()).isEqualTo(200);
		assertThat(JSON.readTree(unchanged.body()).get("display_name").asString()).isEqualTo("새 이름");
	}

	@Test
	void unknownUserIsNotFound() throws Exception {
		assertProblem(send(admin, "PATCH", "/api/users/999999999", "{\"enabled\":false}"), 404, "USER_NOT_FOUND");
	}

	@Test
	void disablingAccountEndsItsSessionAndBlocksLogin() throws Exception {
		String username = register(newUsername(), "OPERATOR");
		HttpClient operator = TestLogin.loggedIn(port, username);

		assertThat(send(admin, "PATCH", "/api/users/" + idOf(username), "{\"enabled\":false}").statusCode())
			.isEqualTo(200);

		assertProblem(send(operator, "GET", "/api/auth/me", null), 401, "UNAUTHENTICATED");
		assertProblem(TestLogin.devLogin(TestLogin.client(), port, username), 401, "UNAUTHENTICATED");
	}

	@Test
	void roleChangeAppliesFromNextRequest() throws Exception {
		String username = register(newUsername(), "OPERATOR");
		HttpClient user = TestLogin.loggedIn(port, username);
		assertThat(send(user, "GET", "/api/users", null).statusCode()).isEqualTo(403);

		send(admin, "PATCH", "/api/users/" + idOf(username), "{\"role\":\"ADMIN\"}");

		assertThat(send(user, "GET", "/api/users", null).statusCode()).isEqualTo(200);
		send(admin, "PATCH", "/api/users/" + idOf(username), "{\"enabled\":false}");
	}

	@Test
	void lastActiveAdminCannotBeDisabledOrDemoted() throws Exception {
		long self = JSON.readTree(send(admin, "GET", "/api/auth/me", null).body()).get("id").asLong();
		// 다른 테스트가 남긴 관리자를 끄고 초기 관리자 하나만 남긴다
		for (JsonNode item : JSON.readTree(send(admin, "GET", "/api/users", null).body()).get("items")) {
			if (item.get("role").asString().equals("ADMIN") && item.get("enabled").asBoolean()
					&& item.get("id").asLong() != self) {
				assertThat(send(admin, "PATCH", "/api/users/" + item.get("id").asLong(), "{\"enabled\":false}")
					.statusCode()).isEqualTo(200);
			}
		}

		assertProblem(send(admin, "PATCH", "/api/users/" + self, "{\"enabled\":false}"), 409, "LAST_ADMIN");
		assertProblem(send(admin, "PATCH", "/api/users/" + self, "{\"role\":\"OPERATOR\"}"), 409, "LAST_ADMIN");

		// 관리자가 둘이면 한 명은 끌 수 있다
		long other = idOf(register(newUsername(), "ADMIN"));
		assertThat(send(admin, "PATCH", "/api/users/" + other, "{\"enabled\":false}").statusCode()).isEqualTo(200);
		JsonNode me = JSON.readTree(send(admin, "GET", "/api/auth/me", null).body());
		assertThat(me.get("role").asString()).isEqualTo("ADMIN");
	}

	@Test
	void logoutEndsSession() throws Exception {
		HttpClient operator = TestLogin.loggedIn(port, register(newUsername(), "OPERATOR"));

		assertThat(send(operator, "POST", "/api/auth/logout", null).statusCode()).isEqualTo(204);

		assertProblem(send(operator, "GET", "/api/auth/me", null), 401, "UNAUTHENTICATED");
	}

	/** 운영자 계정을 등록하고 username 을 돌려준다 */
	private String register(String username, String role) throws Exception {
		HttpResponse<String> response = send(admin, "POST", "/api/users", createBody(username, role));
		assertThat(response.statusCode()).as(response.body()).isEqualTo(201);
		return username;
	}

	private long idOf(String username) throws Exception {
		for (JsonNode item : JSON.readTree(send(admin, "GET", "/api/users", null).body()).get("items")) {
			if (item.get("gitlab_username").asString().equals(username)) {
				return item.get("id").asLong();
			}
		}
		throw new AssertionError("계정이 없다: " + username);
	}

	private static String createBody(String username, String role) {
		return "{\"gitlab_username\":\"" + username + "\",\"display_name\":\"이름\",\"role\":\"" + role + "\"}";
	}

	private static String newUsername() {
		return "user-" + UUID.randomUUID().toString().substring(0, 8);
	}

	/** 상태를 바꾸는 요청에는 CSRF 토큰을 붙인다 */
	private HttpResponse<String> send(HttpClient http, String method, String path, String json) throws Exception {
		HttpRequest.Builder request = HttpRequest.newBuilder(uri(path));
		if (!method.equals("GET")) {
			request.header(TestLogin.CSRF_HEADER, TestLogin.csrf(http));
		}
		if (json != null) {
			request.header("Content-Type", "application/json");
		}
		request.method(method, json == null ? HttpRequest.BodyPublishers.noBody()
				: HttpRequest.BodyPublishers.ofString(json));
		return http.send(request.build(), HttpResponse.BodyHandlers.ofString());
	}

	private JsonNode assertProblem(HttpResponse<String> response, int status, String code) throws Exception {
		assertThat(response.statusCode()).as(response.body()).isEqualTo(status);
		assertThat(response.headers().firstValue("Content-Type")).get()
			.asString()
			.startsWith("application/problem+json");
		JsonNode body = JSON.readTree(response.body());
		assertThat(body.get("status").asInt()).isEqualTo(status);
		assertThat(body.get("code").asString()).isEqualTo(code);
		assertThat(body.get("detail").asString()).isNotBlank();
		assertThat(body.get("instance").asString()).isEqualTo(response.uri().getPath());
		return body;
	}

	private URI uri(String path) {
		return URI.create("http://localhost:" + port + path);
	}

}

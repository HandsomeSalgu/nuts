package com.a201.backend.web;

import static org.assertj.core.api.Assertions.assertThat;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;

import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.context.annotation.Import;

import com.a201.backend.TestcontainersConfiguration;

/** API 문서 화면: dev 처럼 켜면 로그인 없이 보이고, 운영처럼 끄면 없다 */
class SwaggerTests {

	static HttpResponse<String> get(int port, String path) throws Exception {
		return HttpClient.newHttpClient().send(
				HttpRequest.newBuilder(URI.create("http://localhost:" + port + path)).GET().build(),
				HttpResponse.BodyHandlers.ofString());
	}

	@Nested
	@Import(TestcontainersConfiguration.class)
	@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT,
			properties = { "SWAGGER_ENABLED=true", "SWAGGER_PATH_PREFIX=/dev" })
	class Enabled {

		@Value("${local.server.port}")
		int port;

		@Test
		void docsListApiWithoutLogin() throws Exception {
			HttpResponse<String> response = get(port, "/v3/api-docs");

			assertThat(response.statusCode()).isEqualTo(200);
			assertThat(response.body()).contains("\"/api/tasks\"").contains("\"url\":\"/dev\"");
			// 문서의 필드 이름도 실제 API 처럼 snake_case 다 (Try it out 예시를 그대로 보내도 되게)
			assertThat(response.body()).contains("\"equipment_id\"").doesNotContain("\"equipmentId\":{");
		}

		@Test
		void uiLooksForDocsUnderPrefix() throws Exception {
			assertThat(get(port, "/swagger-ui/index.html").statusCode()).isEqualTo(200);

			HttpResponse<String> config = get(port, "/v3/api-docs/swagger-config");
			assertThat(config.statusCode()).isEqualTo(200);
			assertThat(config.body()).contains("\"url\":\"/dev/v3/api-docs\"");
		}

	}

	@Nested
	@Import(TestcontainersConfiguration.class)
	@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
	class DisabledByDefault {

		@Value("${local.server.port}")
		int port;

		@Test
		void docsAreAbsent() throws Exception {
			assertThat(get(port, "/v3/api-docs").statusCode()).isEqualTo(404);
			assertThat(get(port, "/swagger-ui/index.html").statusCode()).isEqualTo(404);
		}

	}

}

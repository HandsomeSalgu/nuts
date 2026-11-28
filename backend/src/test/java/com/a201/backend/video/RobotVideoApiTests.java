package com.a201.backend.video;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

import com.a201.backend.TestLogin;
import com.a201.backend.TestcontainersConfiguration;
import com.sun.net.httpserver.HttpServer;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 로봇 카메라 영상 중계 (API 8.4). 로봇 web_video_server 대신 MJPEG 프레임 3장을 보내고 닫는 가짜 서버를 띄운다.
 */
@Import(TestcontainersConfiguration.class)
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
class RobotVideoApiTests {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private static final String WRIST_TOPIC = "/wrist/color/image_raw";

	/** 가짜 로봇이 404 를 주는 토픽 (그 카메라를 켜지 않은 로봇) */
	private static final String MISSING_TOPIC = "/head/missing";

	private static final List<String> requests = new CopyOnWriteArrayList<>();

	private static HttpServer fakeRobot;

	@DynamicPropertySource
	static void fakeWebVideoServer(DynamicPropertyRegistry registry) throws IOException {
		fakeRobot = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
		fakeRobot.createContext("/stream", exchange -> {
			String query = exchange.getRequestURI().getQuery();
			requests.add(query);
			if (query.contains("topic=" + MISSING_TOPIC)) {
				exchange.sendResponseHeaders(404, -1);
				exchange.close();
				return;
			}
			exchange.getResponseHeaders().add("Content-Type", "multipart/x-mixed-replace;boundary=frame");
			exchange.sendResponseHeaders(200, 0);
			try (OutputStream body = exchange.getResponseBody()) {
				for (int i = 0; i < 3; i++) {
					byte[] jpeg = ("FAKE-JPEG-" + i).getBytes(StandardCharsets.US_ASCII);
					body.write(("--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + jpeg.length + "\r\n\r\n")
						.getBytes(StandardCharsets.US_ASCII));
					body.write(jpeg);
					body.write("\r\n".getBytes(StandardCharsets.US_ASCII));
					body.flush();
				}
			}
		});
		fakeRobot.start();
		registry.add("a201.video.base-url", () -> "http://127.0.0.1:" + fakeRobot.getAddress().getPort() + "/");
		// 목록은 한 칸만 덮어써도 통째로 바뀌므로 이름까지 다 적는다
		registry.add("a201.video.cameras[0].name", () -> "front");
		registry.add("a201.video.cameras[0].topic", () -> MISSING_TOPIC);
		registry.add("a201.video.cameras[1].name", () -> "wrist");
		registry.add("a201.video.cameras[1].topic", () -> WRIST_TOPIC);
	}

	@AfterAll
	static void stopFakeRobot() {
		if (fakeRobot != null) {
			fakeRobot.stop(0);
		}
	}

	@Value("${local.server.port}")
	int port;

	@Test
	void relaysMjpegFromRobot() throws Exception {
		HttpResponse<String> response = get(TestLogin.loggedIn(port), "/api/robots/mm-01/video?camera=WRIST");

		assertThat(response.statusCode()).as(response.body()).isEqualTo(200);
		assertThat(response.headers().firstValue("Content-Type")).get()
			.asString()
			.startsWith("multipart/x-mixed-replace")
			.contains("boundary=frame");
		assertThat(response.headers().firstValue("Cache-Control")).contains("no-store");
		assertThat(response.body()).contains("FAKE-JPEG-0", "FAKE-JPEG-1", "FAKE-JPEG-2").contains("--frame");
		// 로봇에는 토픽과 NFR-06 크기로 요청한다
		assertThat(requests).anySatisfy(query -> assertThat(query).contains("topic=" + WRIST_TOPIC)
			.contains("type=mjpeg")
			.contains("width=640")
			.contains("height=480"));
	}

	@Test
	void robotErrorIsServiceUnavailable() throws Exception {
		// 기본 카메라(front)의 토픽을 가짜 로봇이 404 로 답한다
		assertProblem(get(TestLogin.loggedIn(port), "/api/robots/mm-01/video"), 503, "VIDEO_UNREACHABLE");
	}

	@Test
	void badRequestsAreProblems() throws Exception {
		HttpClient operator = TestLogin.loggedIn(port);

		assertProblem(get(operator, "/api/robots/mm-01/video?camera=side"), 400, "INVALID_REQUEST");
		assertProblem(get(operator, "/api/robots/mm-99/video"), 404, "ROBOT_NOT_FOUND");
		assertProblem(get(TestLogin.client(), "/api/robots/mm-01/video?camera=wrist"), 401, "UNAUTHENTICATED");
	}

	private HttpResponse<String> get(HttpClient http, String path) throws Exception {
		return http.send(HttpRequest.newBuilder(URI.create("http://localhost:" + port + path)).GET().build(),
				HttpResponse.BodyHandlers.ofString());
	}

	private static void assertProblem(HttpResponse<String> response, int status, String code) throws Exception {
		assertThat(response.statusCode()).as(response.body()).isEqualTo(status);
		assertThat(response.headers().firstValue("Content-Type")).get().asString().startsWith("application/problem+json");
		JsonNode body = JSON.readTree(response.body());
		assertThat(body.get("code").asString()).isEqualTo(code);
	}

}

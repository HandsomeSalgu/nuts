package com.a201.backend.video;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.Semaphore;
import java.util.function.Function;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

import com.a201.backend.video.VideoProperties.Camera;
import com.a201.backend.video.VideoUnavailableException.Reason;

/**
 * 로봇 web_video_server 의 MJPEG(multipart JPEG)를 관제 화면에 그대로 넘긴다 (API 8.4, NFR-06). 저장하지 않는다.
 * 스트림 형식(mjpeg, ros_compressed)은 {@link VideoProperties#streamType()}. 둘 다 multipart/x-mixed-replace 로 온다.
 * 화면 하나가 로봇 연결 하나를 쓴다. 화면이 닫히면 로봇 연결도 닫고, 로봇 연결이 끝나면 화면 응답도 끝낸다.
 */
@Component
@EnableConfigurationProperties(VideoProperties.class)
class VideoRelay {

	private static final Logger log = LoggerFactory.getLogger(VideoRelay.class);

	private static final int BUFFER_SIZE = 16 * 1024;

	private final VideoProperties properties;

	private final Semaphore viewers;

	private final HttpClient http;

	VideoRelay(VideoProperties properties) {
		this.properties = properties;
		this.viewers = new Semaphore(Math.max(1, properties.maxViewers()));
		this.http = HttpClient.newBuilder().connectTimeout(properties.connectTimeout()).build();
	}

	/**
	 * 카메라를 고르고 로봇에 붙는다. 붙고 나면 start 로 응답을 시작하고 끝날 때까지 넘긴다.
	 * 로봇에 붙기 전 실패는 예외(400, {@link VideoUnavailableException})로 내서 응답이 Problem Details 가 되게 하고,
	 * 넘기는 중 끊김은 조용히 끝낸다.
	 *
	 * @param cameraName null 이면 기본 카메라(front)
	 * @param start      로봇이 준 Content-Type (multipart/x-mixed-replace; boundary=…) 으로 응답을 시작하고 본문 스트림을 준다
	 */
	void relay(String robotId, String cameraName, Function<String, OutputStream> start) throws IOException {
		Camera camera = properties.camera(cameraName)
			.orElseThrow(() -> new ResponseStatusException(HttpStatus.BAD_REQUEST,
					"camera: 모르는 카메라다 (front, wrist): " + cameraName));
		if (!properties.configured() || camera.topic() == null || camera.topic().isBlank()) {
			throw new VideoUnavailableException(Reason.VIDEO_NOT_CONFIGURED,
					"로봇 " + robotId + " 의 " + camera.name() + " 카메라 영상 주소가 설정되지 않았다");
		}
		if (!viewers.tryAcquire()) {
			throw new VideoUnavailableException(Reason.VIDEO_BUSY,
					"동시에 볼 수 있는 영상은 " + properties.maxViewers() + "개까지다");
		}
		try {
			Upstream upstream = open(robotId, camera);
			try (InputStream stream = upstream.body()) {
				copy(stream, start.apply(upstream.contentType()));
			}
		}
		finally {
			viewers.release();
		}
	}

	private record Upstream(String contentType, InputStream body) {

	}

	private Upstream open(String robotId, Camera camera) {
		URI uri = streamUri(camera);
		HttpResponse<InputStream> response;
		try {
			response = http.send(HttpRequest.newBuilder(uri).timeout(properties.connectTimeout()).GET().build(),
					HttpResponse.BodyHandlers.ofInputStream());
		}
		catch (IOException e) {
			throw unreachable(robotId, camera, e.getClass().getSimpleName());
		}
		catch (InterruptedException e) {
			Thread.currentThread().interrupt();
			throw unreachable(robotId, camera, "중단됨");
		}
		String type = response.headers().firstValue("Content-Type").orElse("");
		if (response.statusCode() != 200 || !type.startsWith("multipart/")) {
			closeQuietly(response.body());
			throw unreachable(robotId, camera, "HTTP " + response.statusCode() + " " + type);
		}
		return new Upstream(type, response.body());
	}

	/**
	 * web_video_server 주소. mjpeg: /stream?topic=…&type=mjpeg&width=…&height=…&quality=…,
	 * ros_compressed: /stream?topic=…&type=ros_compressed (크기·품질 인자를 읽지 않아 붙이지 않는다)
	 */
	URI streamUri(Camera camera) {
		String base = properties.baseUrl().replaceAll("/+$", "");
		// 토픽의 / 는 그대로 둔다. Jazzy web_video_server 는 %2F 를 풀지 않고 "Invalid topic name" 으로 거절한다
		// (11/18 실물). / 는 쿼리 값에 써도 되는 글자다 (RFC 3986 3.4)
		String topic = URLEncoder.encode(camera.topic(), StandardCharsets.UTF_8).replace("%2F", "/");
		String stream = base + "/stream?topic=" + topic;
		if (VideoProperties.ROS_COMPRESSED.equals(properties.streamType())) {
			return URI.create(stream + "&type=" + VideoProperties.ROS_COMPRESSED);
		}
		return URI.create(stream + "&type=" + VideoProperties.MJPEG + "&width=" + properties.width() + "&height="
				+ properties.height() + "&quality=" + properties.quality());
	}

	/** 한 쪽이 끝날 때까지 넘긴다. 화면이 닫혀 쓰기가 실패하면 그대로 끝낸다 (로봇 연결은 부른 쪽이 닫는다) */
	private static void copy(InputStream upstream, OutputStream body) {
		byte[] buffer = new byte[BUFFER_SIZE];
		try {
			int read;
			while ((read = upstream.read(buffer)) != -1) {
				body.write(buffer, 0, read);
				body.flush();
			}
		}
		catch (IOException e) {
			// 화면이 닫혔거나 로봇 연결이 끊겼다. 둘 다 정상 종료로 본다
			log.debug("영상 중계 끝: {}", e.toString());
		}
	}

	private VideoUnavailableException unreachable(String robotId, Camera camera, String why) {
		log.warn("로봇 {} 의 {} 영상에 붙지 못했다 ({})", robotId, camera.name(), why);
		return new VideoUnavailableException(Reason.VIDEO_UNREACHABLE,
				"로봇 " + robotId + " 의 " + camera.name() + " 영상에 붙지 못했다");
	}

	private static void closeQuietly(InputStream stream) {
		try {
			stream.close();
		}
		catch (IOException e) {
			// 닫기 실패는 무시한다
		}
	}

}

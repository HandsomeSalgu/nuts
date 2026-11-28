package com.a201.backend.video;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.ByteArrayOutputStream;
import java.time.Duration;
import java.util.List;

import org.junit.jupiter.api.Test;

import com.a201.backend.video.VideoProperties.Camera;
import com.a201.backend.video.VideoUnavailableException.Reason;

class VideoRelayTest {

	private static VideoProperties properties(String baseUrl, String frontTopic) {
		return properties(baseUrl, frontTopic, null);
	}

	private static VideoProperties properties(String baseUrl, String frontTopic, String streamType) {
		return new VideoProperties(baseUrl,
				List.of(new Camera("front", frontTopic), new Camera("wrist", "/wrist/color/image_raw")), 640, 480, 70, 4,
				Duration.ofSeconds(1), streamType);
	}

	@Test
	void notConfiguredWithoutUrlOrTopic() {
		VideoRelay noUrl = new VideoRelay(properties("", "/head/image_raw"));
		assertThatThrownBy(() -> noUrl.relay("mm-01", "wrist", type -> new ByteArrayOutputStream()))
			.isInstanceOfSatisfying(VideoUnavailableException.class,
					e -> assertThat(e.reason()).isEqualTo(Reason.VIDEO_NOT_CONFIGURED));

		VideoRelay noFrontTopic = new VideoRelay(properties("http://robot:8080", ""));
		assertThatThrownBy(() -> noFrontTopic.relay("mm-01", null, type -> new ByteArrayOutputStream()))
			.isInstanceOfSatisfying(VideoUnavailableException.class,
					e -> assertThat(e.reason()).isEqualTo(Reason.VIDEO_NOT_CONFIGURED));
	}

	@Test
	void robotNotListeningIsUnreachableQuickly() throws Exception {
		int closedPort;
		try (java.net.ServerSocket socket = new java.net.ServerSocket(0)) {
			closedPort = socket.getLocalPort();
		}
		VideoRelay relay = new VideoRelay(properties("http://127.0.0.1:" + closedPort, ""));

		long started = System.nanoTime();
		assertThatThrownBy(() -> relay.relay("mm-01", "wrist", type -> new ByteArrayOutputStream()))
			.isInstanceOfSatisfying(VideoUnavailableException.class,
					e -> assertThat(e.reason()).isEqualTo(Reason.VIDEO_UNREACHABLE));
		assertThat(Duration.ofNanos(System.nanoTime() - started)).isLessThan(Duration.ofSeconds(4));
	}

	@Test
	void streamUriKeepsTopicSlashesAndAddsSize() {
		VideoRelay relay = new VideoRelay(properties("http://robot:8080/", ""));

		assertThat(relay.streamUri(new Camera("wrist", "/wrist/color/image_raw")).toString())
			.isEqualTo("http://robot:8080/stream?topic=/wrist/color/image_raw&type=mjpeg&width=640&height=480"
					+ "&quality=70");
	}

	@Test
	void rosCompressedPassesCameraJpegWithoutSizeOrQuality() {
		VideoRelay relay = new VideoRelay(properties("http://robot:8080", "", " ros_compressed "));

		assertThat(relay.streamUri(new Camera("front", "/head_camera/image_raw")).toString())
			.isEqualTo("http://robot:8080/stream?topic=/head_camera/image_raw&type=ros_compressed");
	}

	@Test
	void streamTypeDefaultsToMjpegAndRejectsUnknown() {
		assertThat(properties("http://robot:8080", "", "").streamType()).isEqualTo(VideoProperties.MJPEG);
		assertThatThrownBy(() -> properties("http://robot:8080", "", "h264"))
			.isInstanceOf(IllegalArgumentException.class)
			.hasMessageContaining("h264");
	}

	@Test
	void cameraNameIgnoresCaseAndDefaultsToFront() {
		VideoProperties props = properties("http://robot:8080", "/head/image_raw");

		assertThat(props.camera(null)).get().extracting(Camera::name).isEqualTo("front");
		assertThat(props.camera(" WRIST ")).get().extracting(Camera::name).isEqualTo("wrist");
		assertThat(props.camera("side")).isEmpty();
	}

}

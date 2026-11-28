package com.a201.backend.video;

import java.time.Duration;
import java.util.List;
import java.util.Locale;
import java.util.Optional;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.util.StringUtils;

/**
 * 로봇 카메라 영상 중계 설정 (API 8.4). 로봇의 web_video_server(HTTP MJPEG)에 붙는다.
 *
 * @param baseUrl        로봇 web_video_server 주소 (예: http://192.168.0.10:8080). 비우면 영상을 주지 않는다 (503)
 * @param cameras        고를 수 있는 카메라. name 은 쿼리 camera 값, topic 은 그 카메라의 ROS 이미지 토픽.
 *                       topic 이 비어 있으면 아직 설치하지 않은 카메라다 (503)
 * @param width          로봇에 요청할 가로 픽셀 (NFR-06 640)
 * @param height         로봇에 요청할 세로 픽셀 (NFR-06 480)
 * @param quality        JPEG 품질 1~100
 * @param maxViewers     동시에 열 수 있는 영상 수. 화면 하나가 로봇 연결 하나를 쓰므로 로봇(Pi) 부하를 막는다
 * @param connectTimeout 로봇에 붙고 응답 머리를 받을 때까지 기다리는 시간
 * @param streamType     web_video_server 스트림 형식. {@value #MJPEG}(비우면 이것) = 로봇이 원본 영상을 받아 JPEG 로 다시 압축한다.
 *                       {@value #ROS_COMPRESSED} = 카메라 노드가 이미 낸 JPEG({토픽}/compressed, 녹화와 같은 것)를 그대로 넘긴다.
 *                       로봇 CPU 를 덜 쓰는 대신 width·height·quality 는 무시되고 카메라 노드 설정(640×480, JPEG 품질)을 따른다.
 *                       압축 토픽이 없는 시뮬레이션은 mjpeg 를 쓴다
 */
@ConfigurationProperties("a201.video")
public record VideoProperties(String baseUrl, List<Camera> cameras, int width, int height, int quality,
		int maxViewers, Duration connectTimeout, String streamType) {

	/** 기본 카메라 (NFR-06 ④ "기본은 C920") */
	public static final String DEFAULT_CAMERA = "front";

	/** web_video_server 가 원본 영상을 다시 압축하는 형식 (기본) */
	public static final String MJPEG = "mjpeg";

	/** web_video_server 가 {토픽}/compressed 의 JPEG 를 그대로 넘기는 형식 */
	public static final String ROS_COMPRESSED = "ros_compressed";

	public VideoProperties {
		if (streamType == null || streamType.isBlank()) {
			streamType = MJPEG;
		}
		streamType = streamType.strip();
		if (!streamType.equals(MJPEG) && !streamType.equals(ROS_COMPRESSED)) {
			throw new IllegalArgumentException(
					"a201.video.stream-type 은 " + MJPEG + " 또는 " + ROS_COMPRESSED + " 이다: " + streamType);
		}
	}

	public boolean configured() {
		return StringUtils.hasText(baseUrl);
	}

	/**
	 * 이름은 대소문자를 가리지 않는다. 모르는 이름이면 비어 있다. 이름이 빠진 설정 항목은 건너뛴다
	 * (목록 설정은 한 칸만 덮어써도 통째로 바뀌어 이름이 빠질 수 있다).
	 */
	public Optional<Camera> camera(String name) {
		String wanted = name == null || name.isBlank() ? DEFAULT_CAMERA : name.strip().toLowerCase(Locale.ROOT);
		return cameras == null ? Optional.empty()
				: cameras.stream()
					.filter(camera -> camera != null && camera.name() != null && camera.name().equalsIgnoreCase(wanted))
					.findFirst();
	}

	/** @param topic 비어 있으면 아직 설치하지 않은 카메라 */
	public record Camera(String name, String topic) {

	}

}

package com.a201.backend.video;

import java.io.IOException;
import java.io.UncheckedIOException;

import org.springframework.http.HttpHeaders;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.a201.backend.task.TaskService;

import jakarta.servlet.http.HttpServletResponse;

/**
 * 로봇 카메라 영상 (API 8.4, 운영자). 관제 화면은 &lt;img src="/api/robots/mm-01/video?camera=wrist"&gt; 로 바로 띄운다.
 * 보는 카메라를 바꿀 때는 camera 만 바꾼 주소로 다시 연다 (카메라 전환 API 는 두지 않는다, 8.5).
 */
@RestController
@RequestMapping("/api/robots/{robotId}")
class RobotVideoController {

	private final TaskService taskService;

	private final VideoRelay relay;

	RobotVideoController(TaskService taskService, VideoRelay relay) {
		this.taskService = taskService;
		this.relay = relay;
	}

	/**
	 * MJPEG 스트림 (multipart/x-mixed-replace). 로봇 연결이 끝나거나 화면이 닫히면 끝난다.
	 * 로봇에 붙기 전 실패는 Problem Details(404 ROBOT_NOT_FOUND, 400, 503 VIDEO_*)로 낸다.
	 *
	 * @param camera front(C920, 기본) 또는 wrist(D405)
	 */
	@GetMapping("/video")
	void video(@PathVariable String robotId, @RequestParam(required = false) String camera,
			HttpServletResponse response) throws IOException {
		taskService.requireRobot(robotId);
		relay.relay(robotId, camera, contentType -> {
			response.setStatus(HttpServletResponse.SC_OK);
			response.setContentType(contentType);
			// 프록시·브라우저가 영상을 모아 두지 않게 한다
			response.setHeader(HttpHeaders.CACHE_CONTROL, "no-store");
			response.setHeader("X-Accel-Buffering", "no");
			try {
				return response.getOutputStream();
			}
			catch (IOException e) {
				throw new UncheckedIOException(e);
			}
		});
	}

}

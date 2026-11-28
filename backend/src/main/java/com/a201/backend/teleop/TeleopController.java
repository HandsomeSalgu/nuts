package com.a201.backend.teleop;

import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.a201.backend.auth.OperatorPrincipal;
import com.a201.backend.robot.TeleopLocateResult;
import com.a201.backend.robot.TeleopSessions;
import com.a201.backend.task.TaskService;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * 원격 조작 세션 시작·끝과 터치 위치 (API 8.6, 원격 조작 규격 7장).
 * 명령은 /ws/teleop 으로 받는다 ({@link TeleopSocketHandler}). 누가 할 수 있는지(T-6)는 미정이라 로그인한 운영자 모두다.
 */
@RestController
@RequestMapping("/api/robots/{robotId}/teleop")
class TeleopController {

	private final TaskService taskService;

	private final TeleopSessions sessions;

	TeleopController(TaskService taskService, TeleopSessions sessions) {
		this.taskService = taskService;
		this.sessions = sessions;
	}

	/** 세션 시작. 로봇이 받아들이면 201 (실물 첫 시작 때 팔 토크를 켜므로 8초까지 기다린다) */
	@PostMapping
	@ResponseStatus(HttpStatus.CREATED)
	SessionResponse start(@PathVariable String robotId, @Valid @RequestBody StartRequest request,
			@AuthenticationPrincipal OperatorPrincipal operator) {
		taskService.requireRobot(robotId);
		sessions.start(robotId, request.sessionId(), operator.userId());
		return new SessionResponse(request.sessionId());
	}

	/** 세션 끝. 열린 세션이 없어도, 로봇이 답하지 않아도 204 */
	@DeleteMapping
	@ResponseStatus(HttpStatus.NO_CONTENT)
	void end(@PathVariable String robotId) {
		taskService.requireRobot(robotId);
		sessions.end(robotId);
	}

	/** 손목 영상 화소 → 점. 팔은 움직이지 않고 세션이 없어도 된다 (원격 조작 규격 4.6) */
	@PostMapping("/locate")
	TeleopLocateResult locate(@PathVariable String robotId, @Valid @RequestBody LocateRequest request) {
		taskService.requireRobot(robotId);
		return sessions.locate(robotId, request.u(), request.v());
	}

	/** @param sessionId 화면이 만든 세션 ID. 로봇에 그대로 넘긴다 */
	record StartRequest(@NotBlank @Size(max = 64) @Pattern(regexp = "[A-Za-z0-9_-]+") String sessionId) {

	}

	record SessionResponse(String sessionId) {

	}

	/** 손목 색 영상(640×480) 화소 [px]. 영상 밖이면 로봇이 OUT_OF_IMAGE 로 답한다 */
	record LocateRequest(@NotNull Double u, @NotNull Double v) {

	}

}

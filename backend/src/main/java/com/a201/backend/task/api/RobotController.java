package com.a201.backend.task.api;

import java.time.OffsetDateTime;

import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.a201.backend.robot.RobotEventLogService;
import com.a201.backend.robot.RobotStateStore;
import com.a201.backend.task.TaskService;
import com.a201.backend.web.PageResponse;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;

/** 로봇 상태 API (API 8장). 현재 상태, 배포 전 "로봇 작업 중" 확인, 연결·정지 기록이 있다. */
@RestController
@RequestMapping("/api/robots")
class RobotController {

	/** 최신순. 같은 시각이면 나중에 남긴 것이 먼저다 */
	private static final Sort NEWEST_FIRST = Sort.by(Sort.Order.desc("occurredAt"), Sort.Order.desc("id"));

	private final TaskService taskService;

	private final RobotStateStore robotStates;

	private final RobotEventLogService eventLogs;

	RobotController(TaskService taskService, RobotStateStore robotStates, RobotEventLogService eventLogs) {
		this.taskService = taskService;
		this.robotStates = robotStates;
		this.eventLogs = eventLogs;
	}

	/** 서버 메모리의 최신 로봇 state 와 연결 상태 (API 8.1) */
	@GetMapping("/{robotId}")
	RobotStatusResponse status(@PathVariable String robotId) {
		taskService.requireRobot(robotId);
		return robotStates.get(robotId)
			.map(snapshot -> RobotStatusResponse.of(snapshot, taskService))
			.orElseGet(() -> RobotStatusResponse.unknown(robotId));
	}

	@GetMapping("/{robotId}/busy")
	RobotBusyResponse busy(@PathVariable String robotId) {
		return taskService.findInProgress(robotId)
				.map(task -> new RobotBusyResponse(robotId, true, task.getId(), task.getStatus()))
				.orElseGet(() -> new RobotBusyResponse(robotId, false, null, null));
	}

	/** 연결·정지·고장 기록 (API 8.3). 일어난 시각이 from 이상, to 미만이고 최신순이다 */
	@GetMapping("/{robotId}/events")
	PageResponse<RobotEventResponse> events(@PathVariable String robotId,
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime from,
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime to,
			@RequestParam(defaultValue = "0") @Min(0) @Max(PageResponse.MAX_PAGE) int page,
			@RequestParam(defaultValue = PageResponse.DEFAULT_SIZE) @Min(1) @Max(PageResponse.MAX_SIZE) int size) {
		taskService.requireRobot(robotId);
		return PageResponse.from(eventLogs.find(robotId, from == null ? null : from.toInstant(),
				to == null ? null : to.toInstant(), PageRequest.of(page, size, NEWEST_FIRST)), RobotEventResponse::from);
	}

}

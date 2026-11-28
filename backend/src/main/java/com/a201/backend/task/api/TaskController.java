package com.a201.backend.task.api;

import java.net.URI;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.Set;

import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.a201.backend.auth.OperatorPrincipal;
import com.a201.backend.robot.OperatorCommands;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskFilter;
import com.a201.backend.task.TaskService;
import com.a201.backend.task.TaskStatus;
import com.a201.backend.web.PageResponse;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;

/** 작업 생성·조회, 중단·재개·종료, 정비 승인, 결과 확인·점검 요청 처리 API. */
@RestController
@RequestMapping("/api/tasks")
class TaskController {

	private final TaskService taskService;

	private final OperatorCommands operatorCommands;

	TaskController(TaskService taskService, OperatorCommands operatorCommands) {
		this.taskService = taskService;
		this.operatorCommands = operatorCommands;
	}

	@PostMapping
	ResponseEntity<TaskResponse> create(@Valid @RequestBody CreateTaskRequest request) {
		Task task = taskService.create(request.equipmentId(), request.anomalyEventId());
		return ResponseEntity.created(URI.create("/api/tasks/" + task.getId())).body(TaskResponse.from(task));
	}

	/**
	 * 작업 목록·이력 (API 4.3). 시각은 오프셋이 있는 ISO-8601 이어야 하고, 없으면 400 이다.
	 * 점검 요청 목록은 status=ESCALATED&inspection=OPEN 이다 (API 5.1).
	 *
	 * @param status 쉼표로 여러 개. 예: PENDING,RUNNING,HALTED. 빈 항목은 뺀다
	 * @param from   생성 시각이 이 시각 이상
	 * @param to     생성 시각이 이 시각 미만
	 */
	@GetMapping
	PageResponse<TaskSummaryResponse> list(
			@RequestParam(required = false) Set<TaskStatus> status,
			@RequestParam(name = "equipment_id", required = false) String equipmentId,
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime from,
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime to,
			@RequestParam(required = false) TaskFilter.Review review,
			@RequestParam(required = false) TaskFilter.Inspection inspection,
			@RequestParam(defaultValue = "0") @Min(0) @Max(PageResponse.MAX_PAGE) int page,
			@RequestParam(defaultValue = PageResponse.DEFAULT_SIZE) @Min(1) @Max(PageResponse.MAX_SIZE) int size) {
		TaskFilter filter = new TaskFilter(status, equipmentId, instant(from), instant(to), review, inspection);
		return PageResponse.from(taskService.search(filter, page, size), TaskSummaryResponse::from);
	}

	@GetMapping("/{taskId}")
	TaskResponse get(@PathVariable long taskId) {
		return TaskResponse.from(taskService.get(taskId));
	}

	/** 상태 변경과 운영자 조작 타임라인 (API 4.4) */
	@GetMapping("/{taskId}/history")
	TaskHistoryResponse history(@PathVariable long taskId) {
		return TaskHistoryResponse.of(taskService.history(taskId));
	}

	/** 중단 (FR-23, API 4.5). RUNNING 작업만. 로봇 응답은 operator_action.updated 로 알린다 */
	@PostMapping("/{taskId}/stop")
	ResponseEntity<OperatorActionResponse> stop(@PathVariable long taskId,
			@AuthenticationPrincipal OperatorPrincipal operator) {
		return ResponseEntity.accepted()
			.body(OperatorActionResponse.from(operatorCommands.stop(taskId, operator.userId())));
	}

	/** 재개 (D10, API 4.6). HALTED 작업만. 로봇 응답은 operator_action.updated 로 알린다 */
	@PostMapping("/{taskId}/resume")
	ResponseEntity<OperatorActionResponse> resume(@PathVariable long taskId,
			@AuthenticationPrincipal OperatorPrincipal operator) {
		return ResponseEntity.accepted()
			.body(OperatorActionResponse.from(operatorCommands.resume(taskId, operator.userId())));
	}

	/** 종료 (API 4.7). PENDING·HALTED 작업만. 응답은 작업 상세(4.2)다 */
	@PostMapping("/{taskId}/abort")
	TaskResponse abort(@PathVariable long taskId, @AuthenticationPrincipal OperatorPrincipal operator) {
		operatorCommands.abort(taskId, operator.userId());
		return TaskResponse.from(taskService.get(taskId));
	}

	/**
	 * 정비 승인·거절 (API 4.13). 승인을 기다리는(server_stage = APPROVAL) 진행 중인 작업에 한 번만 남긴다.
	 * 응답은 작업 상세(4.2)다
	 */
	@PostMapping("/{taskId}/approval")
	TaskResponse decideApproval(@PathVariable long taskId, @Valid @RequestBody DecideApprovalRequest request,
			@AuthenticationPrincipal OperatorPrincipal operator) {
		operatorCommands.decideApproval(taskId, request.approved(), request.note(), operator.userId());
		return TaskResponse.from(taskService.get(taskId));
	}

	/** 사람 결과 확인 (FR-19, API 4.8). COMPLETED 작업에 한 번만 남긴다. 응답은 작업 상세(4.2)다 */
	@PostMapping("/{taskId}/review")
	TaskResponse review(@PathVariable long taskId, @Valid @RequestBody ReviewTaskRequest request,
			@AuthenticationPrincipal OperatorPrincipal operator) {
		return TaskResponse.from(taskService.review(taskId, request.passed(), request.note(), operator.userId()));
	}

	/** 점검 요청 처리 (FR-04, API 5.2). ESCALATED 작업에 한 번만 남긴다. 응답은 작업 상세(4.2)다 */
	@PostMapping("/{taskId}/inspection/resolve")
	TaskResponse resolveInspection(@PathVariable long taskId, @Valid @RequestBody ResolveInspectionRequest request,
			@AuthenticationPrincipal OperatorPrincipal operator) {
		return TaskResponse.from(taskService.resolveInspection(taskId, request.note(), operator.userId()));
	}

	private static Instant instant(OffsetDateTime time) {
		return time == null ? null : time.toInstant();
	}

}

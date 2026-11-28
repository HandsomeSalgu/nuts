package com.a201.backend.web;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.http.ProblemDetail;

import com.a201.backend.task.InvalidTaskTransitionException;
import com.a201.backend.task.TaskConflictException;
import com.a201.backend.task.TaskConflictException.Reason;
import com.a201.backend.task.TaskStatus;

/** 처리기가 오류마다 code 를 붙이는지 직접 확인한다. ROBOT_BUSY 는 API 가 없는 작업 시작에서만 나서 API 테스트로는 볼 수 없다. */
class ApiExceptionHandlerTest {

	private final ApiExceptionHandler handler = new ApiExceptionHandler();

	@Test
	void robotBusyConflict() {
		ProblemDetail problem = handler.conflict(new TaskConflictException(Reason.ROBOT_BUSY, "로봇 mm-01 이 다른 작업을 맡고 있다"));

		assertThat(problem.getStatus()).isEqualTo(409);
		assertThat(problem.getProperties()).containsEntry(ApiExceptionHandler.CODE, "ROBOT_BUSY");
	}

	@Test
	void invalidTransition() {
		ProblemDetail problem = handler.invalidTransition(new InvalidTaskTransitionException(17L, TaskStatus.RUNNING, "종료"));

		assertThat(problem.getStatus()).isEqualTo(409);
		assertThat(problem.getProperties()).containsEntry(ApiExceptionHandler.CODE, "INVALID_TRANSITION");
		assertThat(problem.getDetail()).contains("RUNNING");
	}

	@Test
	void unexpectedErrorHidesItsMessage() {
		ProblemDetail problem = handler.unexpected(new IllegalStateException("DB 비밀번호가 틀렸다"));

		assertThat(problem.getStatus()).isEqualTo(500);
		assertThat(problem.getProperties()).containsEntry(ApiExceptionHandler.CODE, "INTERNAL_ERROR");
		assertThat(problem.getDetail()).doesNotContain("비밀번호");
	}

	@Test
	void fieldNamesAreShownInSnakeCase() {
		assertThat(ApiExceptionHandler.snakeCase("equipmentId")).isEqualTo("equipment_id");
		assertThat(ApiExceptionHandler.snakeCase("anomalyEventId")).isEqualTo("anomaly_event_id");
		assertThat(ApiExceptionHandler.snakeCase("taskId")).isEqualTo("task_id");
		assertThat(ApiExceptionHandler.snakeCase("status")).isEqualTo("status");
	}

	@Test
	void statusWithoutSpecificReasonGetsGenericCode() {
		assertThat(ErrorCode.forStatus(HttpStatus.BAD_REQUEST)).isEqualTo(ErrorCode.INVALID_REQUEST);
		assertThat(ErrorCode.forStatus(HttpStatus.PAYLOAD_TOO_LARGE)).isEqualTo(ErrorCode.INVALID_REQUEST);
		assertThat(ErrorCode.forStatus(HttpStatus.SERVICE_UNAVAILABLE)).isEqualTo(ErrorCode.INTERNAL_ERROR);
	}

}

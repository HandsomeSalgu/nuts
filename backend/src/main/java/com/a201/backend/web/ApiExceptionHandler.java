package com.a201.backend.web;

import java.util.Locale;
import java.util.stream.Collectors;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.ProblemDetail;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.util.StringUtils;
import org.springframework.web.HttpMediaTypeNotSupportedException;
import org.springframework.web.HttpRequestMethodNotSupportedException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.context.request.WebRequest;
import org.springframework.web.method.annotation.HandlerMethodValidationException;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.servlet.mvc.method.annotation.ResponseEntityExceptionHandler;
import org.springframework.web.servlet.resource.NoResourceFoundException;

import com.a201.backend.anomaly.ExternalIdConflictException;
import com.a201.backend.auth.LoginRejectedException;
import com.a201.backend.auth.UserConflictException;
import com.a201.backend.auth.UserNotFoundException;
import com.a201.backend.equipment.EquipmentConflictException;
import com.a201.backend.equipment.EquipmentNotFoundException;
import com.a201.backend.metrics.InterventionNotFoundException;
import com.a201.backend.metrics.InvalidInterventionException;
import com.a201.backend.robot.TeleopException;
import com.a201.backend.task.InvalidEquipmentIdException;
import com.a201.backend.task.InvalidTaskTransitionException;
import com.a201.backend.task.RobotNotFoundException;
import com.a201.backend.task.TaskAlreadyRecordedException;
import com.a201.backend.task.TaskConflictException;
import com.a201.backend.task.TaskNotFoundException;
import com.a201.backend.video.VideoUnavailableException;

/**
 * 모든 API 오류를 Problem Details(application/problem+json)로 보내고 code(ErrorCode)를 붙인다.
 * Spring 이 직접 내는 오류(검증 실패, 잘못된 JSON, 경로 값 형식, 없는 경로, 메서드·형식 불일치)도 같은 형식으로 맞춘다.
 */
@RestControllerAdvice
public class ApiExceptionHandler extends ResponseEntityExceptionHandler {

	static final String CODE = "code";

	/** 원격 조작을 로봇이 거절한 사유 (API 8.6 TELEOP_REJECTED) */
	static final String REASON = "reason";

	private static final Logger log = LoggerFactory.getLogger(ApiExceptionHandler.class);

	@ExceptionHandler(InvalidEquipmentIdException.class)
	ProblemDetail invalidEquipmentId(InvalidEquipmentIdException e) {
		return problem(ErrorCode.INVALID_EQUIPMENT_ID, e.getMessage());
	}

	@ExceptionHandler(TaskNotFoundException.class)
	ProblemDetail taskNotFound(TaskNotFoundException e) {
		return problem(ErrorCode.TASK_NOT_FOUND, e.getMessage());
	}

	@ExceptionHandler(RobotNotFoundException.class)
	ProblemDetail robotNotFound(RobotNotFoundException e) {
		return problem(ErrorCode.ROBOT_NOT_FOUND, e.getMessage());
	}

	@ExceptionHandler(InvalidTaskTransitionException.class)
	ProblemDetail invalidTransition(InvalidTaskTransitionException e) {
		return problem(ErrorCode.INVALID_TRANSITION, e.getMessage());
	}

	@ExceptionHandler(TaskConflictException.class)
	ProblemDetail conflict(TaskConflictException e) {
		ErrorCode code = switch (e.reason()) {
			case EQUIPMENT_BUSY -> ErrorCode.EQUIPMENT_BUSY;
			case ROBOT_BUSY -> ErrorCode.ROBOT_BUSY;
			case ANOMALY_EVENT_USED -> ErrorCode.ANOMALY_EVENT_USED;
			case RESUME_PENDING -> ErrorCode.RESUME_PENDING;
			case ROBOT_OFFLINE -> ErrorCode.ROBOT_OFFLINE;
			case ORDER_RESULT_PENDING -> ErrorCode.ORDER_RESULT_PENDING;
		};
		return problem(code, e.getMessage());
	}

	@ExceptionHandler(TaskAlreadyRecordedException.class)
	ProblemDetail alreadyRecorded(TaskAlreadyRecordedException e) {
		ErrorCode code = switch (e.reason()) {
			case ALREADY_REVIEWED -> ErrorCode.ALREADY_REVIEWED;
			case ALREADY_RESOLVED -> ErrorCode.ALREADY_RESOLVED;
		};
		return problem(code, e.getMessage());
	}

	@ExceptionHandler(UserNotFoundException.class)
	ProblemDetail userNotFound(UserNotFoundException e) {
		return problem(ErrorCode.USER_NOT_FOUND, e.getMessage());
	}

	@ExceptionHandler(UserConflictException.class)
	ProblemDetail userConflict(UserConflictException e) {
		ErrorCode code = switch (e.reason()) {
			case GITLAB_USERNAME_TAKEN -> ErrorCode.GITLAB_USERNAME_TAKEN;
			case LAST_ADMIN -> ErrorCode.LAST_ADMIN;
		};
		return problem(code, e.getMessage());
	}

	@ExceptionHandler(InterventionNotFoundException.class)
	ProblemDetail interventionNotFound(InterventionNotFoundException e) {
		return problem(ErrorCode.INTERVENTION_NOT_FOUND, e.getMessage());
	}

	@ExceptionHandler(InvalidInterventionException.class)
	ProblemDetail invalidIntervention(InvalidInterventionException e) {
		return problem(ErrorCode.INVALID_REQUEST, e.getMessage());
	}

	@ExceptionHandler(EquipmentNotFoundException.class)
	ProblemDetail equipmentNotFound(EquipmentNotFoundException e) {
		return problem(ErrorCode.EQUIPMENT_NOT_FOUND, e.getMessage());
	}

	@ExceptionHandler(EquipmentConflictException.class)
	ProblemDetail equipmentConflict(EquipmentConflictException e) {
		ErrorCode code = switch (e.reason()) {
			case EQUIPMENT_ID_TAKEN -> ErrorCode.EQUIPMENT_ID_TAKEN;
			case EQUIPMENT_INACTIVE -> ErrorCode.EQUIPMENT_INACTIVE;
		};
		return problem(code, e.getMessage());
	}

	@ExceptionHandler(ExternalIdConflictException.class)
	ProblemDetail externalIdConflict(ExternalIdConflictException e) {
		return problem(ErrorCode.EXTERNAL_ID_CONFLICT, e.getMessage());
	}

	/** 로봇 영상을 지금 줄 수 없다 (API 8.4). 화면은 잠시 뒤 다시 연다 */
	@ExceptionHandler(VideoUnavailableException.class)
	ProblemDetail videoUnavailable(VideoUnavailableException e) {
		ErrorCode code = switch (e.reason()) {
			case VIDEO_NOT_CONFIGURED -> ErrorCode.VIDEO_NOT_CONFIGURED;
			case VIDEO_UNREACHABLE -> ErrorCode.VIDEO_UNREACHABLE;
			case VIDEO_BUSY -> ErrorCode.VIDEO_BUSY;
		};
		return problem(code, e.getMessage());
	}

	/**
	 * 원격 조작을 시작하거나 터치 위치를 물을 수 없다 (API 8.6). 로봇이 거절하면 로봇 사유를 reason 으로 더 싣는다
	 */
	@ExceptionHandler(TeleopException.class)
	ProblemDetail teleop(TeleopException e) {
		ErrorCode code = switch (e.reason()) {
			case ROBOT_OFFLINE -> ErrorCode.ROBOT_OFFLINE;
			case ROBOT_BUSY -> ErrorCode.ROBOT_BUSY;
			case TELEOP_ACTIVE -> ErrorCode.TELEOP_ACTIVE;
			case TELEOP_REJECTED -> ErrorCode.TELEOP_REJECTED;
			case ROBOT_NO_RESPONSE -> ErrorCode.ROBOT_NO_RESPONSE;
		};
		ProblemDetail problem = problem(code, e.getMessage());
		if (e.robotReason() != null) {
			problem.setProperty(REASON, e.robotReason());
		}
		return problem;
	}

	/** 개발용 로그인(API 9.1)에서 없거나 꺼진 계정 */
	@ExceptionHandler(LoginRejectedException.class)
	ProblemDetail loginRejected(LoginRejectedException e) {
		return problem(ErrorCode.UNAUTHENTICATED, e.getMessage());
	}

	/** 예상하지 못한 오류. 내부 내용은 로그에만 남기고 응답에는 싣지 않는다. */
	@ExceptionHandler(Exception.class)
	ProblemDetail unexpected(Exception e) {
		log.error("처리하지 못한 오류", e);
		return problem(ErrorCode.INTERNAL_ERROR, "서버 내부 오류가 났다");
	}

	/** Spring 이 직접 내는 오류에 code 와 알아볼 수 있는 detail 을 붙인다. */
	@Override
	protected ResponseEntity<Object> handleExceptionInternal(Exception ex, Object body, HttpHeaders headers,
			HttpStatusCode statusCode, WebRequest request) {
		ProblemDetail problem = (body instanceof ProblemDetail detail) ? detail : ProblemDetail.forStatus(statusCode);
		String readable = readableDetail(ex);
		if (readable != null) {
			problem.setDetail(readable);
		}
		if (problem.getDetail() == null) {
			// Spring 이 설명을 비워 두는 오류도 있어 상태 이름이라도 넣는다 (detail 은 항상 있다)
			HttpStatus status = HttpStatus.resolve(statusCode.value());
			problem.setDetail(status != null ? status.getReasonPhrase() : "HTTP " + statusCode.value());
		}
		problem.setProperty(CODE, ErrorCode.forStatus(statusCode).name());
		return super.handleExceptionInternal(ex, problem, headers, statusCode, request);
	}

	private static String readableDetail(Exception ex) {
		if (ex instanceof MethodArgumentNotValidException invalid) {
			return invalid.getBindingResult().getFieldErrors().stream()
					.map(error -> snakeCase(error.getField()) + ": " + error.getDefaultMessage())
					.collect(Collectors.joining(", "));
		}
		if (ex instanceof HttpMessageNotReadableException) {
			return "요청 본문을 읽을 수 없다. JSON 형식과 필드 값을 확인한다";
		}
		if (ex instanceof HandlerMethodValidationException invalid) {
			// 쿼리 값의 범위 검사(@Min, @Max 등)
			return invalid.getParameterValidationResults().stream()
					.flatMap(result -> result.getResolvableErrors().stream()
							.map(error -> snakeCase(result.getMethodParameter().getParameterName()) + ": "
									+ error.getDefaultMessage()))
					.collect(Collectors.joining(", "));
		}
		if (ex instanceof MethodArgumentTypeMismatchException mismatch) {
			// 같은 쿼리를 여러 번 넣으면(status=A&status=B) 값이 배열로 온다
			Object value = mismatch.getValue() instanceof Object[] values
					? StringUtils.arrayToCommaDelimitedString(values) : mismatch.getValue();
			return snakeCase(mismatch.getName()) + " 값의 형식이 맞지 않다: " + value;
		}
		if (ex instanceof ResponseStatusException status) {
			// 컨트롤러가 직접 막은 요청. 이유가 없으면 상태 이름을 쓴다
			return status.getReason();
		}
		if (ex instanceof NoResourceFoundException notFound) {
			return "없는 경로다: /" + notFound.getResourcePath();
		}
		if (ex instanceof HttpRequestMethodNotSupportedException method) {
			return method.getMethod() + " 는 이 경로에서 쓸 수 없다. 쓸 수 있는 메서드: "
					+ String.join(", ", method.getSupportedMethods() == null ? new String[0] : method.getSupportedMethods());
		}
		if (ex instanceof HttpMediaTypeNotSupportedException mediaType) {
			return "Content-Type " + mediaType.getContentType() + " 은 받지 않는다. application/json 으로 보낸다";
		}
		return null;
	}

	/** 응답 JSON 이 snake_case 라 필드 이름도 같은 모양으로 알려준다 (equipmentId → equipment_id). */
	static String snakeCase(String name) {
		return name.replaceAll("([a-z0-9])([A-Z])", "$1_$2").toLowerCase(Locale.ROOT);
	}

	private static ProblemDetail problem(ErrorCode code, String detail) {
		ProblemDetail problem = ProblemDetail.forStatusAndDetail(code.status(), detail);
		problem.setProperty(CODE, code.name());
		return problem;
	}

}

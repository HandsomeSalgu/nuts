package com.a201.backend.metrics;

import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.stream.Collectors;

import com.a201.backend.equipment.MeasurementSource;
import com.a201.backend.task.FailureCode;
import com.a201.backend.task.OperatorAction;
import com.a201.backend.task.OperatorActionSource;
import com.a201.backend.task.OperatorActionType;
import com.a201.backend.task.StepOutcome;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskReview;
import com.a201.backend.task.TaskStatus;
import com.a201.backend.task.TaskStatusChange;
import com.a201.backend.task.TaskStep;
import com.a201.backend.task.TaskStepAttempt;

/**
 * 검증 1회차 = 작업 1건 (NFR-01, ERD 6장, -154). 판정은 저장하지 않고 부를 때마다 작업 기록과 서버 밖 개입 기록으로 계산한다.
 * 작업의 하위 목록을 읽으므로 트랜잭션 안에서 쓴다.
 */
public final class Trial {

	/** 단계마다 로봇 자동 재시도가 이보다 많으면 실패 (NFR-01 ③) */
	static final int MAX_RETRIES_PER_STEP = 3;

	/** MVP stub 단계의 STEP_FINISHED.detail 앞머리 (MVP 시나리오 3장). 단계 종류가 아니라 시도마다 본다 */
	static final String STUB_PREFIX = "STUB";

	private final Task task;

	private final List<Intervention> interventions;

	private final MeasurementSource dataSource;

	/**
	 * @param dataSource 원인 이상 이벤트의 데이터 출처 (NFR-04). 직접 만든 작업이면 null. 판정에는 쓰지 않는다 (ERD 6장)
	 */
	Trial(Task task, List<Intervention> interventions, MeasurementSource dataSource) {
		this.task = task;
		this.interventions = List.copyOf(interventions);
		this.dataSource = dataSource;
	}

	public Task task() {
		return task;
	}

	public List<Intervention> interventions() {
		return interventions;
	}

	/** 원인 이상 이벤트의 데이터 출처. 직접 만든 작업이면 null */
	public MeasurementSource dataSource() {
		return dataSource;
	}

	/** 운영자가 관제 화면에서 한 조작. 서버가 보낸 pause 는 빼고, 로봇이 받지 않은 조작(거절·무응답·안 보냄)도 센다 */
	public List<OperatorAction> operatorActions() {
		return task.getOperatorActions()
			.stream()
			.filter(action -> action.getSource() == OperatorActionSource.OPERATOR)
			.toList();
	}

	/** 작업 생성부터 끝까지. 결과 확인은 끝난 뒤라 그 대기 시간은 들어가지 않는다. 끝나지 않았으면 null */
	public Duration duration() {
		return between(task.getCreatedAt(), task.getFinishedAt());
	}

	/** 로봇 자동 재시도 합 */
	public int retries() {
		return task.getSteps().stream().mapToInt(Trial::retries).sum();
	}

	/** 작업이 멈춘 이유를 멈춘 순서대로 (task_status_change 의 HALTED 이유) */
	public List<FailureCode> haltReasons() {
		return task.getStatusChanges()
			.stream()
			.filter(change -> change.getToStatus() == TaskStatus.HALTED)
			.map(TaskStatusChange::getReason)
			.filter(Objects::nonNull)
			.toList();
	}

	/** 단계 시도를 단계 번호·시도 순서대로. 단계 표 1행이 1개다 */
	public List<Attempt> attempts() {
		List<Attempt> attempts = new ArrayList<>();
		for (TaskStep step : task.getSteps()) {
			List<TaskStepAttempt> stepAttempts = step.getAttempts();
			for (int i = 0; i < stepAttempts.size(); i++) {
				attempts.add(new Attempt(step, stepAttempts.get(i), i == stepAttempts.size() - 1));
			}
		}
		return attempts;
	}

	public Verdict verdict() {
		return judge().verdict();
	}

	/** 판정 이유. 성공이면 비어 있다. 예: "ABORTED", "운영자 재개 1회", "단계 5 FASTEN 재시도 4회" */
	public List<String> reasons() {
		return judge().reasons();
	}

	/** 서버 밖 개입을 어디서 무엇을 했는지로. 예: "단계 5 FASTEN: 비트·공구를 끼워 줌 (소켓 빠짐)" */
	public List<String> describeInterventions() {
		return interventions.stream().map(this::describe).toList();
	}

	/** 그 단계에 남긴 서버 밖 개입 */
	List<Intervention> interventionsAt(int stepSeq) {
		return interventions.stream()
			.filter(intervention -> Objects.equals(intervention.getStepSeq(), stepSeq))
			.toList();
	}

	private String describe(Intervention intervention) {
		String where = switch (intervention.getPhase()) {
			case BEFORE, AFTER -> intervention.getPhase().label();
			case STEP -> "단계 " + intervention.getStepSeq() + task.getSteps()
				.stream()
				.filter(step -> step.getSeq() == intervention.getStepSeq())
				.map(step -> " " + step.getStep())
				.findFirst()
				.orElse("");
		};
		return where + ": " + what(intervention);
	}

	/** 개입 종류와 메모. 예: "비트·공구를 끼워 줌 (소켓 빠짐)" */
	static String what(Intervention intervention) {
		String note = intervention.getNote();
		return intervention.getType().label() + (note == null || note.isBlank() ? "" : " (" + note + ")");
	}

	/**
	 * 측정 주관 답(-154, 2026-11-04)의 판정 표를 위에서부터 적용한다.
	 * 실패 → 판정 대기 → 부분성공(사람 개입 있음) → 성공. 끝나지 않은 작업도 실패 조건에 걸리지 않으면 판정 대기다.
	 */
	private Judgement judge() {
		TaskStatus status = task.getStatus();
		TaskReview review = task.getReview();
		List<String> failures = new ArrayList<>();
		if (status.isTerminal() && status != TaskStatus.COMPLETED) {
			failures.add(status.name());
		}
		if (review != null && !review.isPassed()) {
			failures.add("결과 확인 불합격");
		}
		for (TaskStep step : task.getSteps()) {
			int retries = retries(step);
			if (retries > MAX_RETRIES_PER_STEP) {
				failures.add("단계 " + step.getSeq() + " " + step.getStep() + " 재시도 " + retries + "회");
			}
		}
		if (!failures.isEmpty()) {
			return new Judgement(Verdict.FAILURE, failures);
		}
		if (status != TaskStatus.COMPLETED) {
			return new Judgement(Verdict.PENDING, List.of("작업 진행 중 (" + status + ")"));
		}
		if (review == null) {
			return new Judgement(Verdict.PENDING, List.of("결과 확인 전"));
		}
		List<String> interventionReasons = new ArrayList<>();
		Map<OperatorActionType, Long> byAction = operatorActions().stream()
			.collect(Collectors.groupingBy(OperatorAction::getAction, () -> new EnumMap<>(OperatorActionType.class),
					Collectors.counting()));
		byAction.forEach((action, count) -> interventionReasons.add("운영자 " + label(action) + " " + count + "회"));
		if (!interventions.isEmpty()) {
			interventionReasons.add("서버 밖 개입 " + interventions.size() + "회");
		}
		return interventionReasons.isEmpty() ? new Judgement(Verdict.SUCCESS, List.of())
				: new Judgement(Verdict.PARTIAL, interventionReasons);
	}

	/** 한 단계의 자동 재시도는 시도(재개로 다시 시작한 것 포함)마다 보고한 값의 합이다. 보고가 없으면 0 */
	private static int retries(TaskStep step) {
		return step.getAttempts()
			.stream()
			.map(TaskStepAttempt::getRetries)
			.filter(Objects::nonNull)
			.mapToInt(Integer::intValue)
			.sum();
	}

	private static String label(OperatorActionType action) {
		return switch (action) {
			case STOP -> "중단";
			case RESUME -> "재개";
			case ABORT -> "종료";
		};
	}

	static Duration between(Instant start, Instant end) {
		return start == null || end == null ? null : Duration.between(start, end);
	}

	private record Judgement(Verdict verdict, List<String> reasons) {
	}

	/**
	 * 단계 시도 1번.
	 *
	 * @param lastOfStep 그 단계의 마지막 시도인지. 단계에 남긴 서버 밖 개입은 이 행에만 적어 두 번 세지 않게 한다
	 */
	public record Attempt(TaskStep step, TaskStepAttempt attempt, boolean lastOfStep) {

		public StepGroup group() {
			return StepGroup.of(step.getStep());
		}

		/** 로봇이 detail 을 "STUB" 으로 시작해 보고한 시도. 결과 보고가 없는 시도는 실측으로 본다 */
		public boolean stub() {
			return attempt.getDetail() != null && attempt.getDetail().startsWith(STUB_PREFIX);
		}

		/** 결과를 받았거나 서버가 멈춘 것으로 기록한 시도. 진행 중인 시도는 성공률에서 뺀다 */
		public boolean ended() {
			return attempt.getOutcome() != null || attempt.getHaltedAt() != null;
		}

		public boolean succeeded() {
			return attempt.getOutcome() == StepOutcome.SUCCEEDED;
		}

		/** 로봇이 보고한 시작·끝 시각으로 잰다. 어느 하나가 없으면 null */
		public Duration duration() {
			return between(attempt.getStartedAt(), attempt.getFinishedAt());
		}

		public int retries() {
			return attempt.getRetries() == null ? 0 : attempt.getRetries();
		}

	}

}

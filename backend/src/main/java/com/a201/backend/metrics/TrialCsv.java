package com.a201.backend.metrics;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.List;
import java.util.stream.Collectors;

import com.a201.backend.task.Task;
import com.a201.backend.task.TaskReview;
import com.a201.backend.task.TaskStepAttempt;

/**
 * 회차 표·단계 표 CSV (API 4.10, 4.11). 측정 쪽이 엑셀에서 바로 열도록 UTF-8 BOM 과 CRLF 로 쓰고,
 * 시각은 KST "yyyy-MM-dd HH:mm:ss", 소요 시간은 초(소수 셋째 자리)다.
 */
final class TrialCsv {

	static final ZoneId KST = ZoneId.of("Asia/Seoul");

	private static final DateTimeFormatter TIME = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss").withZone(KST);

	private static final String BOM = "﻿";

	private static final String LINE = "\r\n";

	/** 여러 값을 한 칸에 넣을 때 */
	private static final String JOIN = "; ";

	private static final List<String> TRIAL_HEADER = List.of("작업 ID", "설비 ID", "시작 시각", "끝 시각", "소요 시간(초)",
			"최종 상태", "결과 확인", "판정", "판정 이유", "운영자 조작 횟수", "서버 밖 개입 횟수", "서버 밖 개입 내용", "로봇 자동 재시도 합",
			"멈춘 이유", "이상 신호 데이터 출처");

	private static final List<String> STEP_HEADER = List.of("작업 ID", "지시", "단계 번호", "단계", "묶음", "시도", "측정", "결과",
			"재시도", "실패 코드", "비트", "시작 시각", "끝 시각", "소요 시간(초)", "상세", "서버 밖 개입");

	private TrialCsv() {
	}

	/** 1행 = 작업 1건 */
	static String trials(List<Trial> trials) {
		StringBuilder csv = new StringBuilder(BOM).append(row(TRIAL_HEADER));
		for (Trial trial : trials) {
			Task task = trial.task();
			csv.append(row(List.of(String.valueOf(task.getId()), task.getEquipmentId(), time(task.getCreatedAt()),
					time(task.getFinishedAt()), seconds(trial.duration()), task.getStatus().name(),
					review(task.getReview()), trial.verdict().label(), text(String.join(JOIN, trial.reasons())),
					String.valueOf(trial.operatorActions().size()), String.valueOf(trial.interventions().size()),
					text(String.join(JOIN, trial.describeInterventions())), String.valueOf(trial.retries()),
					trial.haltReasons().stream().map(Enum::name).collect(Collectors.joining(JOIN)),
					trial.dataSource() == null ? "" : trial.dataSource().name())));
		}
		return csv.toString();
	}

	/** 1행 = 단계 시도 1번 */
	static String steps(List<Trial> trials) {
		StringBuilder csv = new StringBuilder(BOM).append(row(STEP_HEADER));
		for (Trial trial : trials) {
			for (Trial.Attempt row : trial.attempts()) {
				TaskStepAttempt attempt = row.attempt();
				String interventions = !row.lastOfStep() ? ""
						: trial.interventionsAt(row.step().getSeq())
							.stream()
							.map(Trial::what)
							.collect(Collectors.joining(JOIN));
				csv.append(row(List.of(String.valueOf(trial.task().getId()), row.step().getOrderType().name(),
						String.valueOf(row.step().getSeq()), row.step().getStep().name(), row.group().label(),
						String.valueOf(attempt.getAttempt()), row.stub() ? "stub" : "실측", result(attempt),
						attempt.getRetries() == null ? "" : String.valueOf(attempt.getRetries()), failure(attempt),
						text(attempt.getBitId()), time(attempt.getStartedAt()), time(attempt.getFinishedAt()),
						seconds(row.duration()), text(attempt.getDetail()), text(interventions))));
			}
		}
		return csv.toString();
	}

	/** 서버가 결과 보고 없이 멈춘 시도는 HALTED, 진행 중이면 빈칸 */
	private static String result(TaskStepAttempt attempt) {
		if (attempt.getOutcome() != null) {
			return attempt.getOutcome().name();
		}
		return attempt.getHaltedAt() != null ? "HALTED" : "";
	}

	private static String failure(TaskStepAttempt attempt) {
		if (attempt.getFailureCode() != null) {
			return attempt.getFailureCode().name();
		}
		return attempt.getHaltReason() == null ? "" : attempt.getHaltReason().name();
	}

	private static String review(TaskReview review) {
		if (review == null) {
			return "";
		}
		return review.isPassed() ? "통과" : "불합격";
	}

	private static String time(Instant time) {
		return time == null ? "" : TIME.format(time);
	}

	private static String seconds(Duration duration) {
		return duration == null ? "" : BigDecimal.valueOf(duration.toMillis(), 3).toPlainString();
	}

	/**
	 * 사람·로봇이 쓴 글. 엑셀이 수식으로 읽지 않게 = + - @ 탭·CR 로 시작하면 앞에 ' 를 붙인다 (CSV 수식 주입).
	 * 숫자 칸에는 쓰지 않는다
	 */
	static String text(String value) {
		if (value == null || value.isEmpty()) {
			return "";
		}
		return "=+-@\t\r".indexOf(value.charAt(0)) >= 0 ? "'" + value : value;
	}

	private static String row(List<String> cells) {
		return cells.stream().map(TrialCsv::cell).collect(Collectors.joining(",")) + LINE;
	}

	/** RFC 4180: 쉼표·따옴표·줄바꿈이 있으면 따옴표로 감싸고 안의 따옴표는 두 번 쓴다 */
	static String cell(String value) {
		if (value.chars().noneMatch(c -> ",\"\r\n".indexOf(c) >= 0)) {
			return value;
		}
		return "\"" + value.replace("\"", "\"\"") + "\"";
	}

}

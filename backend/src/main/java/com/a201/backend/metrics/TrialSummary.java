package com.a201.backend.metrics;

import java.time.Duration;
import java.util.Arrays;
import java.util.List;
import java.util.Objects;
import java.util.function.Predicate;

/**
 * 검증 회차 요약 (API 4.12, -154). NFR-01 성공률은 성공 회차 / 전체 회차다. 부분성공은 성공에 넣지 않는다.
 * 단계 묶음의 성공률·시간은 실측 시도로만 내고, stub 시도는 횟수만 센다.
 *
 * @param successRate 회차가 없으면 null
 * @param retries     로봇 자동 재시도 합
 */
public record TrialSummary(int trials, VerdictCounts verdicts, Double successRate, int retries,
		List<GroupStats> groups) {

	public static TrialSummary of(List<Trial> trials) {
		List<Trial.Attempt> attempts = trials.stream().flatMap(trial -> trial.attempts().stream()).toList();
		VerdictCounts verdicts = new VerdictCounts(count(trials, Verdict.SUCCESS), count(trials, Verdict.PARTIAL),
				count(trials, Verdict.FAILURE), count(trials, Verdict.PENDING));
		return new TrialSummary(trials.size(), verdicts, ratio(verdicts.success(), trials.size()),
				trials.stream().mapToInt(Trial::retries).sum(), Arrays.stream(StepGroup.values())
					.map(group -> GroupStats.of(group,
							attempts.stream().filter(attempt -> attempt.group() == group).toList()))
					.toList());
	}

	/** 판정별 회차 수 */
	public record VerdictCounts(int success, int partial, int failure, int pending) {
	}

	/**
	 * 단계 묶음 하나.
	 *
	 * @param attempts     시도 수 (stub 포함)
	 * @param stubAttempts stub 시도 수
	 * @param measured     실측 시도의 수치. 실측 시도가 없으면(stub 뿐이거나 시도가 없으면) null
	 */
	public record GroupStats(StepGroup group, int attempts, int stubAttempts, Measured measured) {

		static GroupStats of(StepGroup group, List<Trial.Attempt> attempts) {
			List<Trial.Attempt> measured = attempts.stream().filter(Predicate.not(Trial.Attempt::stub)).toList();
			return new GroupStats(group, attempts.size(), attempts.size() - measured.size(),
					measured.isEmpty() ? null : Measured.of(measured));
		}

	}

	/**
	 * 실측 시도의 수치.
	 *
	 * @param ended       끝난 시도 (결과를 받았거나 서버가 멈춘 것으로 기록). 진행 중인 시도는 빠진다
	 * @param successRate 성공 / 끝난 시도. 끝난 시도가 없으면 null
	 * @param avgSeconds  성공한 시도 중 로봇이 시작·끝 시각을 보고한 것의 평균 소요 시간. 없으면 null
	 * @param maxSeconds  같은 시도의 최대 소요 시간. 없으면 null
	 */
	public record Measured(int attempts, int ended, int succeeded, Double successRate, Double avgSeconds,
			Double maxSeconds, int retries) {

		static Measured of(List<Trial.Attempt> attempts) {
			int ended = (int) attempts.stream().filter(Trial.Attempt::ended).count();
			int succeeded = (int) attempts.stream().filter(Trial.Attempt::succeeded).count();
			List<Duration> durations = attempts.stream()
				.filter(Trial.Attempt::succeeded)
				.map(Trial.Attempt::duration)
				.filter(Objects::nonNull)
				.toList();
			Double avg = durations.isEmpty() ? null
					: round(durations.stream().mapToLong(Duration::toMillis).average().orElseThrow() / 1000.0);
			Double max = durations.stream()
				.max(Duration::compareTo)
				.map(longest -> round(longest.toMillis() / 1000.0))
				.orElse(null);
			return new Measured(attempts.size(), ended, succeeded, ratio(succeeded, ended), avg, max,
					attempts.stream().mapToInt(Trial.Attempt::retries).sum());
		}

	}

	private static int count(List<Trial> trials, Verdict verdict) {
		return (int) trials.stream().filter(trial -> trial.verdict() == verdict).count();
	}

	private static Double ratio(int part, int whole) {
		return whole == 0 ? null : round((double) part / whole);
	}

	/** 소수 셋째 자리까지 */
	private static double round(double value) {
		return Math.round(value * 1000) / 1000.0;
	}

}

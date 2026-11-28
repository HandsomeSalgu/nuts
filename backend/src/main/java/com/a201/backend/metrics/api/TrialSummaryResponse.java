package com.a201.backend.metrics.api;

import static com.a201.backend.task.api.TaskResponse.kst;

import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.List;

import com.a201.backend.metrics.StepGroup;
import com.a201.backend.metrics.TrialSummary;

/**
 * 검증 회차 요약 (API 4.12).
 *
 * @param successRate NFR-01 성공률 = 성공 / 회차. 부분성공은 넣지 않는다. 회차가 없으면 null
 */
record TrialSummaryResponse(OffsetDateTime from, OffsetDateTime to, int trials, TrialSummary.VerdictCounts verdicts,
		Double successRate, int retries, List<Group> groups) {

	static TrialSummaryResponse of(Instant from, Instant to, TrialSummary summary) {
		return new TrialSummaryResponse(kst(from), kst(to), summary.trials(), summary.verdicts(),
				summary.successRate(), summary.retries(), summary.groups().stream().map(Group::from).toList());
	}

	/**
	 * 단계 묶음 하나.
	 *
	 * @param measured 실측 시도의 성공률·시간. stub 시도뿐이면 null 이고 stub_attempts 만 본다
	 */
	record Group(StepGroup group, String name, int attempts, int stubAttempts, TrialSummary.Measured measured) {

		static Group from(TrialSummary.GroupStats stats) {
			return new Group(stats.group(), stats.group().label(), stats.attempts(), stats.stubAttempts(),
					stats.measured());
		}

	}

}

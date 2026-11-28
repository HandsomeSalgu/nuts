package com.a201.backend.metrics.api;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;

import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.a201.backend.metrics.MetricsService;

/**
 * 검증 지표 내려받기 (API 4.10~4.12, NFR-01, -154). 관제 화면에 로그인한 브라우저에서 주소를 열면 받는다.
 * 회차는 생성 시각이 [from, to) 인 작업이다.
 */
@RestController
@RequestMapping("/api/metrics")
class MetricsController {

	private static final ZoneId KST = ZoneId.of("Asia/Seoul");

	private static final DateTimeFormatter FILE_TIME = DateTimeFormatter.ofPattern("yyyyMMdd-HHmm").withZone(KST);

	private static final MediaType CSV = new MediaType("text", "csv", StandardCharsets.UTF_8);

	private final MetricsService metrics;

	MetricsController(MetricsService metrics) {
		this.metrics = metrics;
	}

	/** 회차 표 (API 4.10). 1행 = 작업 1건 */
	@GetMapping("/trials.csv")
	ResponseEntity<byte[]> trials(@RequestParam String from, @RequestParam String to) {
		Range range = Range.of(from, to);
		return csv("trials", range, metrics.trialsCsv(range.from(), range.to()));
	}

	/** 단계 표 (API 4.11). 1행 = 단계 시도 1번 */
	@GetMapping("/steps.csv")
	ResponseEntity<byte[]> steps(@RequestParam String from, @RequestParam String to) {
		Range range = Range.of(from, to);
		return csv("steps", range, metrics.stepsCsv(range.from(), range.to()));
	}

	/** 요약 (API 4.12) */
	@GetMapping("/summary")
	TrialSummaryResponse summary(@RequestParam String from, @RequestParam String to) {
		Range range = Range.of(from, to);
		return TrialSummaryResponse.of(range.from(), range.to(), metrics.summary(range.from(), range.to()));
	}

	/** produces 를 걸면 오류 응답(problem+json)을 보낼 수 없어, 형식은 응답에 직접 붙인다 */
	private static ResponseEntity<byte[]> csv(String name, Range range, String body) {
		String filename = name + "_" + FILE_TIME.format(range.from()) + "_" + FILE_TIME.format(range.to()) + ".csv";
		return ResponseEntity.ok()
			.contentType(CSV)
			.header(HttpHeaders.CONTENT_DISPOSITION, ContentDisposition.attachment().filename(filename).build().toString())
			.body(body.getBytes(StandardCharsets.UTF_8));
	}

	/** 측정 시작~끝. from 이 to 보다 앞이어야 한다 */
	record Range(Instant from, Instant to) {

		static Range of(String from, String to) {
			Range range = new Range(time("from", from), time("to", to));
			if (!range.from().isBefore(range.to())) {
				throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "from 은 to 보다 앞이어야 한다");
			}
			return range;
		}

		/**
		 * 다른 API 처럼 오프셋이 있는 ISO-8601 을 받고, 주소창에 바로 칠 수 있게 오프셋이 없으면 KST 로 본다.
		 * 주소의 + 는 공백으로 읽혀 +09:00 은 %2B09:00 으로 써야 하기 때문이다
		 */
		static Instant time(String name, String value) {
			try {
				return OffsetDateTime.parse(value).toInstant();
			}
			catch (DateTimeParseException withOffset) {
				try {
					return LocalDateTime.parse(value).atZone(KST).toInstant();
				}
				catch (DateTimeParseException withoutOffset) {
					throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
							name + " 값의 형식이 맞지 않다: " + value + " (예: 2026-11-06T14:00)");
				}
			}
		}

	}

}

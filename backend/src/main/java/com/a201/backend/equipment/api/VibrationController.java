package com.a201.backend.equipment.api;

import static com.a201.backend.task.api.TaskResponse.kst;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;

import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.a201.backend.auth.DevicePrincipal;
import com.a201.backend.equipment.MeasurementSource;
import com.a201.backend.equipment.VibrationLevel;
import com.a201.backend.equipment.VibrationPoint;
import com.a201.backend.equipment.VibrationPointView;
import com.a201.backend.equipment.VibrationSample;
import com.a201.backend.equipment.VibrationService;
import com.a201.backend.task.EquipmentIds;

import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;

/**
 * 진동 요약 올리기 (API 6.4, 설비 장치 키)와 진동 기록 (API 6.5, 운영자). #100.
 */
@RestController
@RequestMapping("/api/equipment/{equipmentId}")
class VibrationController {

	/** 6.5 max_points 기본값. @RequestParam 의 defaultValue 로 쓰려고 문자열로 둔다 */
	static final String DEFAULT_MAX_POINTS = "600";

	private final VibrationService vibration;

	private final Clock clock;

	VibrationController(VibrationService vibration, Clock clock) {
		this.vibration = vibration;
		this.clock = clock;
	}

	/**
	 * 등속 구간마다 센서 샘플을 받는다. 장치 키에 묶인 설비의 것만 받는다 (API 9.2).
	 * 같은 (sensor_id, measured_at) 이 다시 오면 저장하지 않지만 accepted 에는 센다.
	 */
	@PostMapping("/vibration-samples")
	@ResponseStatus(HttpStatus.ACCEPTED)
	@SecurityRequirement(name = "device-key")
	Accepted upload(@PathVariable String equipmentId, @AuthenticationPrincipal DevicePrincipal device,
			@Valid @RequestBody UploadRequest request) {
		String id = EquipmentIds.normalize(equipmentId);
		if (device == null || !device.owns(id)) {
			throw new ResponseStatusException(HttpStatus.FORBIDDEN, "이 장치 키로는 설비 " + id + " 의 진동 요약을 올릴 수 없다");
		}
		List<VibrationSample> samples = request.samples()
			.stream()
			.map(sample -> new VibrationSample(sample.sensorId().strip(), sample.measuredAt().toInstant(),
					sample.source(), sample.level(), sample.operating().shaftRps(), sample.operating().direction(),
					sample.features()))
			.toList();
		return new Accepted(vibration.receive(id, samples));
	}

	/**
	 * 진동 기록 (관제 그래프). 기본은 최근 10분, 최대 1시간. 센서마다 점이 max_points 보다 많으면
	 * 같은 간격으로 나눈 구간마다 마지막 값 1개를 준다.
	 *
	 * @param sensorId 비우면 모든 센서
	 */
	@GetMapping("/vibration")
	History history(@PathVariable String equipmentId,
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime from,
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime to,
			@RequestParam(name = "sensor_id", required = false) String sensorId,
			@RequestParam(name = "max_points", defaultValue = DEFAULT_MAX_POINTS) @Min(1) @Max(3600) int maxPoints) {
		Instant end = to != null ? to.toInstant() : clock.instant();
		Instant start = from != null ? from.toInstant() : end.minus(VibrationService.DEFAULT_RANGE);
		if (start.isAfter(end)) {
			throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "from 이 to 보다 늦다");
		}
		if (Duration.between(start, end).compareTo(VibrationService.MAX_RANGE) > 0) {
			throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "from~to 는 1시간 이하여야 한다");
		}
		String sensor = sensorId == null || sensorId.isBlank() ? null : sensorId.strip();
		List<VibrationPoint> points = vibration.history(equipmentId, start, end, sensor, maxPoints);
		return new History(EquipmentIds.normalize(equipmentId), kst(start), kst(end),
				points.stream().map(VibrationPointView::from).toList());
	}

	record Accepted(int accepted) {

	}

	record UploadRequest(@NotEmpty @Size(max = 100) List<@Valid @NotNull SampleRequest> samples) {

	}

	/**
	 * @param level    기준선이 없으면 null
	 * @param features 그래프·판정용 요약 값. 키는 API 6.4 표. 서버는 형식을 따지지 않고 그대로 저장한다
	 */
	record SampleRequest(
			@NotBlank @Size(max = 20) String sensorId,
			@NotNull OffsetDateTime measuredAt,
			@NotNull MeasurementSource source,
			VibrationLevel level,
			@NotNull @Valid Operating operating,
			@NotNull Map<String, Object> features) {

	}

	/**
	 * @param shaftRps  축 회전 속도 (회전/초)
	 * @param direction "+" 또는 "-"
	 */
	record Operating(@NotNull @Positive Double shaftRps,
			@NotNull @Pattern(regexp = "[+-]", message = "+ 또는 - 이다") String direction) {

	}

	/**
	 * @param from·to 실제로 조회한 범위
	 * @param samples 점의 모양은 관제 메시지 equipment.vibration 의 samples 와 같다 (API 10.2)
	 */
	record History(String equipmentId, OffsetDateTime from, OffsetDateTime to, List<VibrationPointView> samples) {

	}

}

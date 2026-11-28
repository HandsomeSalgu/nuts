package com.a201.backend.anomaly.api;

import java.net.URI;
import java.time.OffsetDateTime;
import java.util.Map;

import org.springframework.data.domain.Page;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.a201.backend.anomaly.AnomalyDisposition;
import com.a201.backend.anomaly.AnomalyEvent;
import com.a201.backend.anomaly.AnomalyEventService;
import com.a201.backend.anomaly.AnomalyEventService.Received;
import com.a201.backend.auth.DevicePrincipal;
import com.a201.backend.equipment.MeasurementSource;
import com.a201.backend.equipment.VibrationLevel;
import com.a201.backend.task.EquipmentIds;
import com.a201.backend.web.PageResponse;

import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/** 이상 이벤트 올리기 (API 7.1, 설비 장치 키)와 목록 (API 7.2, 운영자). #102. */
@RestController
@RequestMapping("/api/anomaly-events")
class AnomalyEventController {

	private final AnomalyEventService anomalies;

	AnomalyEventController(AnomalyEventService anomalies) {
		this.anomalies = anomalies;
	}

	/**
	 * 이상 상태가 될 때 게이트웨이가 한 번 보낸다. 새로 받으면 201, 같은 external_id 의 재전송이면 200 과 처음 결과다.
	 * 장치 키에 묶인 설비의 이벤트만 받는다 (API 9.2).
	 */
	@PostMapping
	@SecurityRequirement(name = "device-key")
	ResponseEntity<Created> receive(@AuthenticationPrincipal DevicePrincipal device,
			@Valid @RequestBody ReceiveRequest request) {
		String equipmentId = EquipmentIds.normalize(request.equipmentId());
		if (device == null || !device.owns(equipmentId)) {
			throw new ResponseStatusException(HttpStatus.FORBIDDEN,
					"이 장치 키로는 설비 " + equipmentId + " 의 이상 이벤트를 올릴 수 없다");
		}
		Received received = anomalies.receive(equipmentId, request.externalId().strip(), request.level(),
				request.source(), request.detail(), request.detectedAt().toInstant());
		Created body = new Created(received.event().getId(), received.taskId(), received.event().getDisposition());
		if (!received.created()) {
			return ResponseEntity.ok(body);
		}
		return ResponseEntity.created(URI.create("/api/anomaly-events/" + body.id())).body(body);
	}

	/**
	 * 이상 이벤트 목록. 감지 시각이 늦은 것부터.
	 *
	 * @param from 감지 시각이 이 시각 이상
	 * @param to   감지 시각이 이 시각 미만
	 */
	@GetMapping
	PageResponse<AnomalyEventResponse> list(
			@RequestParam(name = "equipment_id", required = false) String equipmentId,
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime from,
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime to,
			@RequestParam(defaultValue = "0") @Min(0) @Max(PageResponse.MAX_PAGE) int page,
			@RequestParam(defaultValue = PageResponse.DEFAULT_SIZE) @Min(1) @Max(PageResponse.MAX_SIZE) int size) {
		String equipment = equipmentId == null || equipmentId.isBlank() ? null : equipmentId;
		Page<AnomalyEvent> found = anomalies.search(equipment, from == null ? null : from.toInstant(),
				to == null ? null : to.toInstant(), page, size);
		Map<Long, Long> taskIds = anomalies.taskIds(found.map(AnomalyEvent::getId).getContent());
		return PageResponse.from(found, event -> AnomalyEventResponse.from(event, taskIds.get(event.getId())));
	}

	/**
	 * @param externalId 게이트웨이가 만든 UUID
	 * @param detectedAt 세 번째로 임계값을 넘은 진동 요약의 measured_at
	 * @param level      지금은 CRITICAL 만 작업을 만든다
	 * @param detail     판정 근거. 형식을 서버가 따지지 않고 그대로 저장한다 (API 7.1 detail)
	 */
	record ReceiveRequest(
			@NotBlank @Size(max = AnomalyEvent.EXTERNAL_ID_MAX_LENGTH) String externalId,
			@NotBlank String equipmentId,
			@NotNull OffsetDateTime detectedAt,
			@NotNull VibrationLevel level,
			@NotNull MeasurementSource source,
			@NotNull Map<String, Object> detail) {

	}

	/** @param taskId 이 이벤트로 만든 작업. 없으면 null */
	record Created(long id, Long taskId, AnomalyDisposition disposition) {

	}

}

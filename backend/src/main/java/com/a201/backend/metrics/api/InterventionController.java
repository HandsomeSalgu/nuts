package com.a201.backend.metrics.api;

import java.net.URI;
import java.util.List;

import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.a201.backend.auth.OperatorPrincipal;
import com.a201.backend.metrics.Intervention;
import com.a201.backend.metrics.InterventionService;

import jakarta.validation.Valid;

/** 서버 밖 개입의 사후 기록 (API 4.9, -154). 끝난 작업에만 남기고, 잘못 남긴 기록은 지운다. */
@RestController
@RequestMapping("/api/tasks/{taskId}/interventions")
class InterventionController {

	private final InterventionService interventions;

	InterventionController(InterventionService interventions) {
		this.interventions = interventions;
	}

	@PostMapping
	ResponseEntity<InterventionResponse> record(@PathVariable long taskId,
			@Valid @RequestBody InterventionRequest request, @AuthenticationPrincipal OperatorPrincipal operator) {
		Intervention recorded = interventions.record(taskId, request.phase(), request.stepSeq(), request.type(),
				request.note(), operator.userId());
		return ResponseEntity.created(URI.create("/api/tasks/" + taskId + "/interventions/" + recorded.getId()))
			.body(InterventionResponse.from(recorded));
	}

	/** 작업 1건의 기록이라 나누지 않는다. 남긴 순서대로 */
	@GetMapping
	List<InterventionResponse> list(@PathVariable long taskId) {
		return interventions.list(taskId).stream().map(InterventionResponse::from).toList();
	}

	@DeleteMapping("/{interventionId}")
	ResponseEntity<Void> delete(@PathVariable long taskId, @PathVariable long interventionId) {
		interventions.delete(taskId, interventionId);
		return ResponseEntity.noContent().build();
	}

}

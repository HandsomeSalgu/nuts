package com.a201.backend.anomaly;

import java.time.Instant;
import java.util.Map;
import java.util.Objects;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import com.a201.backend.equipment.MeasurementSource;
import com.a201.backend.equipment.VibrationLevel;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/**
 * 설비 게이트웨이가 판정한 이상 이벤트 (ERD 4.4, API 7.1). 작업은 task.anomaly_event_id 로 이 행을 가리킨다.
 */
@Entity
@Table(name = "anomaly_event")
public class AnomalyEvent {

	public static final int EXTERNAL_ID_MAX_LENGTH = 64;

	@Id
	@GeneratedValue(strategy = GenerationType.IDENTITY)
	private Long id;

	@Column(nullable = false)
	private String equipmentId;

	@Column(nullable = false)
	private String externalId;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private VibrationLevel level;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private MeasurementSource source;

	/** 판정 근거. 형식을 서버가 따지지 않고 그대로 저장한다 (API 7.1 detail) */
	@JdbcTypeCode(SqlTypes.JSON)
	private Map<String, Object> detail;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private AnomalyDisposition disposition;

	@Column(nullable = false)
	private Instant detectedAt;

	@Column(nullable = false)
	private Instant receivedAt;

	/** 이상 구간이 끝난 시각. 진동 요약이 모두 NORMAL 로 온 측정 시각 */
	private Instant clearedAt;

	protected AnomalyEvent() {
	}

	AnomalyEvent(String equipmentId, String externalId, VibrationLevel level, MeasurementSource source,
			Map<String, Object> detail, AnomalyDisposition disposition, Instant detectedAt, Instant receivedAt) {
		this.equipmentId = Objects.requireNonNull(equipmentId);
		this.externalId = Objects.requireNonNull(externalId);
		this.level = Objects.requireNonNull(level);
		this.source = Objects.requireNonNull(source);
		this.detail = detail;
		this.disposition = Objects.requireNonNull(disposition);
		this.detectedAt = Objects.requireNonNull(detectedAt);
		this.receivedAt = Objects.requireNonNull(receivedAt);
	}

	void decide(AnomalyDisposition disposition) {
		this.disposition = Objects.requireNonNull(disposition);
	}

	public Long getId() {
		return id;
	}

	public String getEquipmentId() {
		return equipmentId;
	}

	public String getExternalId() {
		return externalId;
	}

	public VibrationLevel getLevel() {
		return level;
	}

	public MeasurementSource getSource() {
		return source;
	}

	public Map<String, Object> getDetail() {
		return detail;
	}

	public AnomalyDisposition getDisposition() {
		return disposition;
	}

	public Instant getDetectedAt() {
		return detectedAt;
	}

	public Instant getReceivedAt() {
		return receivedAt;
	}

	public Instant getClearedAt() {
		return clearedAt;
	}

}

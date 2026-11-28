package com.a201.backend.task;

import java.time.Instant;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;

/**
 * 작업에서 확인·체결한 볼트 하나 (ERD 3.4).
 * 작업을 만들 때 체결 볼트 표에서 그 설비의 볼트와 비트를 옮겨 둔다. 그 뒤 표가 바뀌어도 이 작업은 그때 값을 쓴다.
 */
@Entity
@Table(name = "task_bolt")
public class TaskBolt {

	static final int EVIDENCE_URL_MAX_LENGTH = 300;

	static final int STOP_REASON_MAX_LENGTH = 30;

	@Id
	@GeneratedValue(strategy = GenerationType.IDENTITY)
	private Long id;

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumn(name = "task_id")
	private Task task;

	@Column(nullable = false)
	private String boltId;

	/** 체결 볼트 표에 있는 볼트인지. 로봇이 표에 없는 볼트를 보고하면 false 로 남기고 판정 불가로 본다 */
	@Column(nullable = false)
	private boolean registered;

	/** 체결 볼트 표에서 찾은 비트. 표에 없으면 null */
	private String bitId;

	@Enumerated(EnumType.STRING)
	private TorqueMark torqueMark;

	@Enumerated(EnumType.STRING)
	private RobotVerdict robotVerdict;

	private String evidenceUrl;

	private Instant inspectedAt;

	@Enumerated(EnumType.STRING)
	private FastenResult fastenResult;

	private Float revolutions;

	private String stopReason;

	private Instant fastenedAt;

	/** 정비 뒤 CHECK_BOLT 결과. 점검 때 결과를 덮지 않는다 */
	@Enumerated(EnumType.STRING)
	private RobotVerdict recheckVerdict;

	protected TaskBolt() {
	}

	private TaskBolt(Task task, String boltId, boolean registered, String bitId) {
		this.task = task;
		this.boltId = boltId;
		this.registered = registered;
		this.bitId = bitId;
	}

	static TaskBolt registered(Task task, String boltId, String bitId) {
		return new TaskBolt(task, boltId, true, bitId);
	}

	static TaskBolt unregistered(Task task, String boltId) {
		return new TaskBolt(task, boltId, false, null);
	}

	void recordInspection(InspectionReport report, Instant now) {
		torqueMark = report.torqueMark();
		robotVerdict = report.robotVerdict();
		evidenceUrl = Texts.truncate(report.evidenceUrl(), EVIDENCE_URL_MAX_LENGTH);
		inspectedAt = now;
	}

	void recordRecheck(InspectionReport report) {
		recheckVerdict = report.robotVerdict();
	}

	/** 정비 지시를 다시 보낼 때 지난 확인 결과를 지운다 */
	void clearRecheck() {
		recheckVerdict = null;
	}

	void recordFasten(FastenReport report, Instant now) {
		fastenResult = report.result();
		revolutions = report.revolutions();
		stopReason = Texts.truncate(report.stopReason(), STOP_REASON_MAX_LENGTH);
		fastenedAt = now;
	}

	public String getBoltId() {
		return boltId;
	}

	public boolean isRegistered() {
		return registered;
	}

	public String getBitId() {
		return bitId;
	}

	public TorqueMark getTorqueMark() {
		return torqueMark;
	}

	public RobotVerdict getRobotVerdict() {
		return robotVerdict;
	}

	public String getEvidenceUrl() {
		return evidenceUrl;
	}

	public Instant getInspectedAt() {
		return inspectedAt;
	}

	public FastenResult getFastenResult() {
		return fastenResult;
	}

	public Float getRevolutions() {
		return revolutions;
	}

	public String getStopReason() {
		return stopReason;
	}

	public Instant getFastenedAt() {
		return fastenedAt;
	}

	public RobotVerdict getRecheckVerdict() {
		return recheckVerdict;
	}

}

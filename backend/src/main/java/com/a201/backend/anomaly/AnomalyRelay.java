package com.a201.backend.anomaly;

import java.util.List;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.event.TransactionalEventListener;
import org.springframework.transaction.support.TransactionTemplate;

import com.a201.backend.anomaly.AnomalyEventService.AnomalyEventCreated;
import com.a201.backend.anomaly.api.AnomalyEventResponse;
import com.a201.backend.control.ControlBroadcaster;

/**
 * 이상 이벤트를 받으면 커밋된 뒤 관제 화면에 anomaly.created 를 보낸다 (API 10.2). 항목은 7.2 와 같다.
 * 롤백되면 보내지 않는다. 커밋 뒤라 부른 쪽(API)으로 예외를 내지 않는다 (TaskRelay 와 같은 방식).
 */
@Component
class AnomalyRelay {

	static final String TYPE = "anomaly.created";

	private static final Logger log = LoggerFactory.getLogger(AnomalyRelay.class);

	private final AnomalyEventService anomalies;

	private final ControlBroadcaster broadcaster;

	/** 커밋이 끝난 트랜잭션에 끼지 않도록 새 읽기 트랜잭션으로 읽는다 */
	private final TransactionTemplate readOnlyNew;

	AnomalyRelay(AnomalyEventService anomalies, ControlBroadcaster broadcaster,
			PlatformTransactionManager transactionManager) {
		this.anomalies = anomalies;
		this.broadcaster = broadcaster;
		this.readOnlyNew = new TransactionTemplate(transactionManager);
		this.readOnlyNew.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
		this.readOnlyNew.setReadOnly(true);
	}

	@TransactionalEventListener
	void created(AnomalyEventCreated created) {
		if (!broadcaster.hasListeners()) {
			return;
		}
		try {
			AnomalyEventResponse item = readOnlyNew.execute(status -> {
				AnomalyEvent event = anomalies.get(created.eventId());
				return AnomalyEventResponse.from(event, anomalies.taskIds(List.of(event.getId())).get(event.getId()));
			});
			broadcaster.send(TYPE, item);
		}
		catch (RuntimeException e) {
			log.error("관제 화면에 이상 이벤트 {} 를 보내지 못했다", created.eventId(), e);
		}
	}

}

package com.a201.backend.control;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.after;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.Clock;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.web.socket.CloseStatus;
import org.springframework.web.socket.WebSocketSession;

import tools.jackson.databind.json.JsonMapper;

/** 전송 대기열이 가득 찼을 때 (MR 리뷰 재현). 연결·전송은 {@code ControlSocketTests} 가 실제 서버로 확인한다. */
class ControlBroadcasterTest {

	private final ControlBroadcaster broadcaster = new ControlBroadcaster(JsonMapper.builder().build(),
			Clock.systemUTC());

	private final CountDownLatch release = new CountDownLatch(1);

	@AfterEach
	void shutdown() {
		release.countDown();
		broadcaster.shutdown();
	}

	@Test
	void newScreenIsClosedWhenSendQueueIsFull() throws Exception {
		// 받지 않는 화면의 hello 에서 전송 스레드를 멈추고 대기열을 채운다
		WebSocketSession slow = session("slow");
		doAnswer(invocation -> {
			release.await(5, TimeUnit.SECONDS);
			return null;
		}).when(slow).sendMessage(any());
		broadcaster.open(slow);
		await().atMost(5, TimeUnit.SECONDS).until(broadcaster::hasListeners);
		for (int i = 0; i <= ControlBroadcaster.QUEUE_LIMIT; i++) {
			broadcaster.send("robot.telemetry", Map.of("seq", i));
		}

		WebSocketSession late = session("late");
		broadcaster.open(late);

		// 목록에 넣지 못한 채 열어 두면 아무것도 받지 못한다. 닫아서 화면이 다시 연결하게 한다
		verify(late).close(CloseStatus.SERVICE_OVERLOAD);
		release.countDown();
		verify(late, after(1000).never()).sendMessage(any());
		assertThat(broadcaster.hasListeners()).as("앞서 연결한 화면은 그대로").isTrue();
	}

	private static WebSocketSession session(String id) {
		WebSocketSession session = mock(WebSocketSession.class);
		when(session.getId()).thenReturn(id);
		when(session.isOpen()).thenReturn(true);
		return session;
	}

}

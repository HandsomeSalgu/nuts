package com.a201.backend;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration(proxyBeanMethods = false)
class TimeConfig {

	/**
	 * 시각은 Instant 로 다루고, 응답할 때 KST 로 바꾼다. 테스트에서 고정 시계로 바꿀 수 있게 빈으로 둔다.
	 * PostgreSQL TIMESTAMPTZ 가 마이크로초까지 저장하므로 시계도 마이크로초 아래를 버린다.
	 * 그래야 저장한 직후의 응답과 다시 읽은 값이 같다.
	 */
	@Bean
	Clock clock() {
		return new MicrosecondClock(Clock.systemUTC());
	}

	/** 마이크로초 아래를 버리는 시계. Clock.tick 은 1ms 보다 작은 간격이면 millis() 에서 0 으로 나눈다 (JDK 21) */
	static final class MicrosecondClock extends Clock {

		private final Clock base;

		MicrosecondClock(Clock base) {
			this.base = base;
		}

		@Override
		public ZoneId getZone() {
			return base.getZone();
		}

		@Override
		public Clock withZone(ZoneId zone) {
			return new MicrosecondClock(base.withZone(zone));
		}

		@Override
		public Instant instant() {
			return base.instant().truncatedTo(ChronoUnit.MICROS);
		}

		@Override
		public long millis() {
			return base.millis();
		}

	}

}

package com.a201.backend.task;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.IOException;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.boot.context.properties.bind.Bindable;
import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.boot.context.properties.source.ConfigurationPropertySources;
import org.springframework.boot.env.YamlPropertySourceLoader;
import org.springframework.core.io.ClassPathResource;

import com.a201.backend.task.BoltRegistry.Bolt;
import com.a201.backend.task.ConfigBoltRegistry.Entry;
import com.a201.backend.task.ConfigBoltRegistry.Properties;

/** 설정의 체결 볼트 표. Spring 이 테스트 설정의 표를 읽는 것은 TaskServiceTests 에서 본다. */
class ConfigBoltRegistryTest {

	/** 테스트는 config/application.yml 의 표로 덮어쓰므로, 운영 설정의 표는 여기서 따로 읽어 본다 */
	@Test
	void productionTableIsTheMvpNut() throws IOException {
		var sources = new YamlPropertySourceLoader().load("main", new ClassPathResource("application.yml"));
		List<Entry> bolts = new Binder(ConfigurationPropertySources.from(sources))
				.bind("a201.bolts", Bindable.listOf(Entry.class)).get();

		assertThat(new ConfigBoltRegistry(new Properties(bolts)).boltsOf("eq-lin-01"))
				.as("MVP 시나리오 2장, 통신 규격 5.6").containsExactly(new Bolt("eq-lin-01-b01", "SKT8"));
	}

	@Test
	void idsAreNormalizedAndOrderIsKept() {
		ConfigBoltRegistry registry = registry(new Entry(" EQ_01 ", "eq_01-B2", "PH2"),
				new Entry("eq_01", "eq_01-b1", " "));

		assertThat(registry.boltsOf("eq_01")).as("`_` 가 든 ID 도 그대로 맞는다")
				.containsExactly(new Bolt("eq_01-b2", "PH2"), new Bolt("eq_01-b1", null));
		assertThat(registry.boltsOf("eq-02")).isEmpty();
	}

	@Test
	void duplicateOrMalformedBoltStopsStartup() {
		assertThatThrownBy(() -> registry(new Entry("eq-01", "b1", "HEX3"), new Entry("EQ-01", "B1", "PH2")))
				.isInstanceOf(IllegalStateException.class);
		assertThatThrownBy(() -> registry(new Entry("eq/01", "b1", "HEX3")))
				.isInstanceOf(IllegalArgumentException.class);
	}

	@Test
	void bitIdLongerThanColumnStopsStartup() {
		String bitId = "B".repeat(TaskStepAttempt.BIT_ID_MAX_LENGTH);

		assertThat(registry(new Entry("eq-01", "b1", bitId)).boltsOf("eq-01")).containsExactly(new Bolt("b1", bitId));
		assertThatThrownBy(() -> registry(new Entry("eq-01", "b1", bitId + "B")))
				.isInstanceOf(IllegalArgumentException.class);
	}

	@Test
	void noTableMeansNoBolts() {
		assertThat(new ConfigBoltRegistry(new Properties(null)).boltsOf("eq-01")).isEmpty();
	}

	private static ConfigBoltRegistry registry(Entry... entries) {
		return new ConfigBoltRegistry(new Properties(List.of(entries)));
	}

}

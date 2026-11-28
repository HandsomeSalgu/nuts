package com.a201.backend.task;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullSource;
import org.junit.jupiter.params.provider.ValueSource;

class EquipmentIdsTest {

	@Test
	void spacesAndCaseAreNormalized() {
		assertThat(EquipmentIds.normalize("  EQ-01 ")).isEqualTo("eq-01");
		assertThat(EquipmentIds.normalize("eq_02")).isEqualTo("eq_02");
	}

	@Test
	void fiftyCharactersAreAllowed() {
		String id = "e".repeat(EquipmentIds.MAX_LENGTH);

		assertThat(EquipmentIds.normalize(id)).isEqualTo(id);
		assertThatThrownBy(() -> EquipmentIds.normalize(id + "e")).isInstanceOf(InvalidEquipmentIdException.class);
		assertThat(EquipmentIds.normalizeBoltId(id)).isEqualTo(id);
		assertThatThrownBy(() -> EquipmentIds.normalizeBoltId(id + "e")).isInstanceOf(IllegalArgumentException.class);
	}

	@ParameterizedTest
	@NullSource
	@ValueSource(strings = { "", "   ", "eq 01", "eq/01", "-eq", "_eq", "설비1", "eq.01" })
	void malformedIdsAreRejected(String raw) {
		assertThatThrownBy(() -> EquipmentIds.normalize(raw)).isInstanceOf(InvalidEquipmentIdException.class);
	}

}

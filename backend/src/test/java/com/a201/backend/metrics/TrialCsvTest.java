package com.a201.backend.metrics;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

/** CSV 칸 쓰기 (API 4.10, 4.11) */
class TrialCsvTest {

	@Test
	void cellIsQuotedOnlyWhenNeeded() {
		assertThat(TrialCsv.cell("FASTEN")).isEqualTo("FASTEN");
		assertThat(TrialCsv.cell("")).isEmpty();
		assertThat(TrialCsv.cell("소켓, 다시 끼움")).isEqualTo("\"소켓, 다시 끼움\"");
		assertThat(TrialCsv.cell("\"다시\" 끼움")).isEqualTo("\"\"\"다시\"\" 끼움\"");
		assertThat(TrialCsv.cell("첫 줄\r\n둘째 줄")).isEqualTo("\"첫 줄\r\n둘째 줄\"");
	}

	@Test
	void textStartingLikeFormulaIsNotFormula() {
		for (String formula : new String[] { "=1+1", "+82", "-3", "@SUM(A1)", "\tx", "\rx" }) {
			assertThat(TrialCsv.text(formula)).as(formula).isEqualTo("'" + formula);
		}
		assertThat(TrialCsv.text("STUB: 생략")).isEqualTo("STUB: 생략");
		assertThat(TrialCsv.text(null)).isEmpty();
	}

}

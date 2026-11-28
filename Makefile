.PHONY: check

# 품질 검사 전체 실행 (push 전 필수). 실제 로직은 scripts/check.sh
check:
	@sh scripts/check.sh

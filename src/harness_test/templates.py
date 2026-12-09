"""Templates for .harness_test scaffold, AGENTS.md, tool adapters, and 2 concise skills."""
from __future__ import annotations

from .core import CONFIG_DIR, POLICIES_FILE

BEGIN = "<!-- harness_test:begin -->"
END = "<!-- harness_test:end -->"

DESIGN_SKILL_NAME = "harness_test-design"
AUDIT_SKILL_NAME = "harness_test-audit"

# Created once by `harness_test init` (never overwritten if already present).
INIT_FILES: dict[str, str] = {
    ".gitignore": ".venv/\n",
    # Starts strictly as an empty 0-line file; never overwritten by init or update.
    POLICIES_FILE: "",
}

# Managed .harness_test files synced by `harness_test update` (excludes user state policies.md).
MANAGED_CONFIG_FILES: dict[str, str] = {
    ".gitignore": INIT_FILES[".gitignore"],
}

# Single-file Skill 1 (<= 30 lines, no references/).
DESIGN_SKILL = f"""---
name: {DESIGN_SKILL_NAME}
description: Pre-implementation design review for omitted premises, policy conflicts, security boundaries, and failure handling. Invoke once before coding when a PRD or design draft exists.
---

# /{DESIGN_SKILL_NAME} (입구 — 설계 보완)

새 기능·모듈 착수 전 1회만 실행합니다. `{CONFIG_DIR}/{POLICIES_FILE}`과 요구사항·설계 초안을 읽고 코드 작성 전 빈틈만 짚어 인간이 확정하도록 돕습니다.

## 고정 출력 (4항목)
1. **생략된 전제 & 모호한 표현:** "~할 수 있다" 같은 옵션 문구, 미정의 경계 조건 (최대 5개, 선택지 포함)
2. **기존 정책 충돌 가능성:** `{CONFIG_DIR}/{POLICIES_FILE}` 및 기존 도메인 규칙·권한과 충돌할 수 있는 지점
3. **보안·권한·데이터 노출 경계:** 역할별 조회/수정 권한, 마스킹 대상, 파생 플래그·에러 메시지를 통한 간접 추론(사이드채널) 위험
4. **실패·예외 시 상태 처리:** 중간 단계 실패, 동시성 충돌, 롤백/보상 및 감사 로그 필요 여부

## 종료 규칙
- 인간이 확정한 도메인·보안 기준만 1~2줄로 기록합니다 (도구 사용법·행정 메모 금지):
  `{CONFIG_DIR}/.venv/bin/harness_test policy add "<확정된 도메인/보안 원칙>"` (미설치 시 `harness_test policy add`)
- 확정 후 구현·테스트 단계는 **100% 노하네스(개입 0)**로 자유롭게 진행합니다.
"""

# Single-file Skill 2 (<= 30 lines, no references/).
AUDIT_SKILL = f"""---
name: {AUDIT_SKILL_NAME}
description: Blind post-implementation security and policy audit from git diff, policies, and optional schema/policy context. Invoke once in an isolated session before PR.
---

# /{AUDIT_SKILL_NAME} (출구 — 블라인드 보안·정책 감사)

기능 완성 또는 PR 직전, **이전 구현 대화 맥락이 없는 격리 세션(또는 서브에이전트)**에서 번들 출력만 읽고 적대적으로 감사합니다.
- 번들 수집: `{CONFIG_DIR}/.venv/bin/harness_test bundle [--base <ref> | --staged] [--context <DDL/정책파일>...]` (미설치 시 `harness_test bundle`)
- **금지:** 코드 스타일, 네이밍, 단순 리팩터링, 테스트 개수 지적, 통과된 테스트 로그 재탐색, AI 자동 승인 금지.

## 5대 감사 초점
1. **권한 우회 & 접근 제어 누락:** 인증/인가 체크 누락, 타 프로젝트·타 사용자 리소스 IDOR 접근
2. **정보 노출 & 간접 추론(사이드채널):** 마스킹 누락, 상태 플래그·경고·에러 메시지로 숨겨진 정보 역추론
3. **입력 검증 & 비즈니스 규칙 우회:** 타입/조건 조합 비정상 상태, 경계값·음수·상한 누락 (첨부된 DDL 제약이 차단하는 항목 제외)
4. **감사·추적성 누락:** 민감 데이터(단가·권한·금액 등) 변경 시 전후값 감사 로그 누락
5. **실패 시 상태 오염 & 정책 위반:** 부분 실패 시 롤백/보상 누락, `{CONFIG_DIR}/{POLICIES_FILE}` 위반

## 고정 출력 (3항목)
1. **즉시 수정 필요 (Critical/High):** 파일·위치 + 구체적 공격/오류 시나리오
2. **인간 판단 필요 (Policy Conflict):** 요구사항·정책 충돌로 인간 결정이 필요한 쟁점
3. **판례 등록 후보:** 확정할 영구 정책 1줄 제안 (없으면 생략; 인간 확정 시 `harness_test policy add`)
"""

# Shared root instruction block (strictly <= 10 lines).
AGENT_BLOCK = f"""{BEGIN}
## harness_test (2-Point Design & Security Audit)

- **구현은 자유롭게 (No-Harness):** 코딩·리팩터링·테스트 중에는 잠금이나 절차 강제 없이 자연스럽게 구현합니다.
- **입구 (`/{DESIGN_SKILL_NAME}`):** 새 기능 착수 전 PRD/설계 초안이 있을 때 1회만 호출해 전제·정책 충돌을 정리합니다 (`.agents/skills/{DESIGN_SKILL_NAME}/SKILL.md`).
- **출구 (`/{AUDIT_SKILL_NAME}`):** 구현 완료·PR 직전, 이전 대화 맥락이 없는 격리 세션에서 1회 감사합니다 (`.agents/skills/{AUDIT_SKILL_NAME}/SKILL.md`).
- **정책 기록:** 확정된 도메인·보안 기준만 `{CONFIG_DIR}/{POLICIES_FILE}`에 1~2줄씩 기록합니다. 최종 판단은 항상 인간이 내립니다.
{END}"""

CLAUDE_BLOCK = f"""{BEGIN}
# harness_test shared instructions

@AGENTS.md

Implementation is 100% No-Harness. Optionally invoke `/{DESIGN_SKILL_NAME}` before coding (`.claude/skills/{DESIGN_SKILL_NAME}/SKILL.md`) and `/{AUDIT_SKILL_NAME}` in an isolated session before PR (`.claude/skills/{AUDIT_SKILL_NAME}/SKILL.md`).
{END}"""

GEMINI_BLOCK = f"""{BEGIN}
# harness_test shared instructions

@./AGENTS.md

Implementation is 100% No-Harness. Optionally invoke `/{DESIGN_SKILL_NAME}` before coding (`.agents/skills/{DESIGN_SKILL_NAME}/SKILL.md`) and `/{AUDIT_SKILL_NAME}` in an isolated session before PR (`.agents/skills/{AUDIT_SKILL_NAME}/SKILL.md`).
{END}"""

COPILOT_BLOCK = f"""{BEGIN}
# harness_test

Follow the repository's root `AGENTS.md`. Implementation is 100% No-Harness (no locks or mid-coding procedures).
Optionally use `/{DESIGN_SKILL_NAME}` before coding and `/{AUDIT_SKILL_NAME}` in an isolated session before PR (`.github/skills/`).
{END}"""

CURSOR_RULE = f"""---
description: harness_test 2-Point design & blind security audit (No-Harness implementation)
alwaysApply: true
---

Follow the root `AGENTS.md`. Implementation is 100% No-Harness (no mid-coding locks or procedures).
Optionally invoke `/{DESIGN_SKILL_NAME}` once before coding and `/{AUDIT_SKILL_NAME}` once in an isolated session before PR.
"""

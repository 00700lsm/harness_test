# harness_test

> 구현 중 개입 0 (**100% No-Harness**) — AI 코딩의 입구(설계 보완)와 출구(블라인드 보안·정책 감사) 딱 두 지점만 지원하는 언어 중립적 2-Point 감사 도구

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Version](https://img.shields.io/badge/version-0.1.0-blue)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

---

## 핵심 설계 철학

코딩 구현 과정에 하네스 절차(심볼 잠금, 트레이스, 턴별 판결문)를 강제하면 주의 분산과 토큰 낭비로 구현 품질이 오히려 하락합니다. `harness_test`는 구현 중 개입을 완전히 없애고, 검증 가치가 가장 높은 **입구와 출구 두 지점**만 가볍게 지원합니다.

```text
[입구: 설계 보완]            ──▶  [본편: 구현 & 테스트]      ──▶  [출구: 보안·정책 감사]
/harness_test-design (1회)        100% No-Harness (개입 0)       /harness_test-audit (격리 세션 1회)
모호한 전제·정책 충돌 정리          자연스러운 코딩·테스트          git diff 기반 적대적 감사
확정 기준만 policies.md 기록                                      확정 보안/정책 기준만 누적
```

---

## 시작하기

### 요구 사항

- Python 3.10 이상
- [uv](https://docs.astral.sh/uv/)
- Git

### 대상 프로젝트 초기화

```bash
uvx --from git+https://github.com/00700lsm/harness_test.git harness_test init --here
# 또는 특정 에이전트 프로필만 설치
uvx --from git+https://github.com/00700lsm/harness_test.git harness_test init --here --agents claude,cursor,codex
```

초기화 시 다음이 생성됩니다.
- `.harness_test/` (`policies.md` 초기 0줄 빈 파일, `.gitignore`에 `.venv/` 제외)
- `.harness_test/.venv/bin/harness_test` (대상 프로젝트 의존성에 영향을 주지 않는 격리 CLI, `--no-local-cli`로 생략 가능)
- `AGENTS.md` (10줄 이내 규칙) 및 선택한 에이전트 어댑터
- 단일 파일 스킬 2종 (각 30줄 이내, `references/` 없음):
  - `.agents/skills/harness_test-design/SKILL.md`
  - `.agents/skills/harness_test-audit/SKILL.md`

---

## CLI 명령어

CLI는 LLM API를 직접 호출하지 않으며, Git 저장소라면 언어(Java, Python, TS, Go 등)에 무관하게 동작합니다.

| 명령어 | 역할 |
| :--- | :--- |
| `harness_test init [--here] [--agents ...] [--no-local-cli]` | `.harness_test/`, `AGENTS.md`, 어댑터·스킬 2종, 격리 CLI(`.harness_test/.venv`) 설치 |
| `harness_test update --root . [--dry-run] [--no-local-cli]` | 해시 매니페스트 기반 관리 파일 안전 갱신 (`CONFLICT` 보존, `policies.md` 절대 비덮어쓰기) |
| `harness_test bundle [--base <git_ref>] [--staged] [--context <path>...] [--max-bytes <N>]` | 블라인드 감사용 번들(`git diff` + `policies.md` + 보조 컨텍스트 파일)을 stdout 출력 |
| `harness_test policy add "<내용>"` / `harness_test policy list` | 확정된 도메인·보안 정책 원칙(1~2줄)을 `.harness_test/policies.md`에 추가 및 조회 |

### `bundle` 주요 특징

- **블라인드 보장:** 원문 프롬프트나 대화 이력을 포함하지 않고 `git diff` + `.harness_test/policies.md` + 지정한 `--context` 파일만 묶습니다.
- **노이즈 자동 필터링:** 락파일(`package-lock.json`, `uv.lock`, `gradle.lockfile` 등), 바이너리, 자동생성 파일(`*.min.js`, `*_pb2.py`, `dist/` 등)을 기본 제외하고 요약 표에 명시합니다.
- **오탐 방지용 `--context`:** DDL 스키마(`db/migration/V1__init.sql`)나 공통 권한 정책(`AccessPolicy.java`)을 읽기 전용 참조 컨텍스트로 첨부할 수 있습니다.
- **출력 크기 가드:** Diff가 `--max-bytes`(기본 120,000B)를 초과하면 상단 파일별 요약 목차를 유지하고 `Truncated: yes` 및 잘림 안내를 명시합니다.

---

## 에이전트 연동

| 에이전트 | 프로젝트 지침 | 스킬 경로 |
| :--- | :--- | :--- |
| Codex CLI / OpenCode | `AGENTS.md` | `.agents/skills/harness_test-{design,audit}/SKILL.md` |
| Claude Code | `CLAUDE.md` → `AGENTS.md` | `.claude/skills/harness_test-{design,audit}/SKILL.md` |
| Cursor | `AGENTS.md`, `.cursor/rules/harness_test.mdc` | `.cursor/skills/harness_test-{design,audit}/SKILL.md` |
| Gemini CLI | `GEMINI.md` → `AGENTS.md` | `.agents/skills/harness_test-{design,audit}/SKILL.md` |
| GitHub Copilot | `.github/copilot-instructions.md` | `.github/skills/harness_test-{design,audit}/SKILL.md` |

---

## 설치 후 대상 프로젝트 구조

```text
target-project/
├── AGENTS.md
├── .agents/skills/
│   ├── harness_test-design/SKILL.md
│   └── harness_test-audit/SKILL.md
├── [tool-specific adapters]
└── .harness_test/
    ├── .gitignore              # .venv/ 제외
    ├── .venv/                  # 프로젝트 전용 격리 CLI (Git 미추적)
    ├── agent-install.json      # 해시 기반 안전 업데이트 매니페스트
    └── policies.md             # 확정된 도메인·보안 정책집 (초기 0줄, 절대 덮어쓰기 금지)
```

---

## 명시적 비목표 (Non-Goals)

- **구현 중 개입 금지:** 파일/심볼 잠금, 실행 트레이스 래핑, 세션 강제, 턴별 체크리스트를 두지 않습니다.
- **특정 언어 종속 금지:** Python AST나 특정 테스트 러너에 의존하지 않습니다.
- **사전 법전 편찬 금지:** `.harness_test/policies.md`는 항상 0줄로 시작하며 확정된 도메인·보안 기준만 1~2줄씩 누적합니다.
- **AI 자동 승인 금지:** 모든 정책 충돌과 수정 여부의 최종 판단은 인간이 내립니다.

---

## 개발 및 테스트

```bash
uv sync --extra dev
uv run pytest -q
uv run harness_test --help
```

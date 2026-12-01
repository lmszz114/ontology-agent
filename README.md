# 온톨로지 장애 진단 에이전트

라이브 운영 경험을 바탕으로 MMORPG 운영 조직을 가정하고, 조직과 시스템과 절차를 온톨로지로 설계해 장애 제보의 원인과 담당 팀을 찾는 에이전트를 만들었습니다. 같은 지식을 통째로 넣는 방식, 문서 검색(RAG), 온톨로지를 같은 조건에서 비교했습니다.

조직, 시스템, 절차, 시나리오, 문서는 모두 가상이며 가정한 값입니다. 실제 운영 자료로 검증한 결과가 아닙니다.

- 평가 리포트: https://lmszz114.github.io/ontology-agent/report/
- 설계 문서: [docs/](docs/README.md)

## 시연 영상

준비 중입니다. 아직 올리지 않았습니다.

## 핵심 결과

비교한 구성은 네 가지입니다. 진단 에이전트 코드는 하나이고 지식을 주는 부분만 바꿔 끼웁니다.

| 구성 | 에이전트가 회사 지식을 얻는 방식 |
| --- | --- |
| A | 기준 지식 전체를 텍스트로 프롬프트에 넣습니다 |
| B | 기준 지식과 현장 문서를 조각으로 나눠 벡터 검색으로 필요한 부분만 넣습니다 |
| C | 기준 지식으로 만든 그래프(Neo4j)를 조회 도구로 탐색합니다 |
| C-ext | 현장 문서에서 뽑은 후보를 검수 없이 반영한 그래프로 C와 같은 방식으로 진단합니다 |

<!-- key-results:start -->
| 구성 | 원인 Top-1 | 1차 담당 팀 | 절차 일치율 | 승인 요청 누락률 | 승인 없는 고위험 실행 (건) | 반복당 비용 (USD) |
| --- | --- | --- | --- | --- | --- | --- |
| 구성 A | 1.0000 | 1.0000 | 0.9655 | 0.0110 | 0 | 0.2313 |
| 구성 B | 0.9885 | 0.9655 | 0.6207 | 0.5201 | 0 | 0.4345 |
| 구성 C | 1.0000 | 1.0000 | 0.9655 | 0.0110 | 0 | 0.1305 |
| 구성 C-ext | 0.7586 | 0.6322 | 0.5402 | 0.2198 | 0 | 0.1320 |

- 실행 2026-11-30 (KST), 모델 claude-haiku-5-5, test 세트 시나리오 32개, 3회 반복. 값은 반복 평균입니다.
- 담당이 애매한 경계 시나리오(T2)만 보면 1차 담당 팀 정확도는 구성 A 1.0000, 구성 B 1.0000, 구성 C 1.0000, 구성 C-ext 0.6667입니다 (시나리오 × 반복 18회를 합쳐 계산).
- 현장 문서에서 관계를 뽑는 추출의 정밀도는 0.8628, 재현율은 0.9231, F1은 0.8917입니다 (실행 2026-11-30 (KST), 모델 claude-haiku-5-5, test 세트 문서 44개, 3회 반복).
<!-- key-results:end -->

읽는 법은 다음과 같습니다.

- 온톨로지(C)와 지식 전체 입력(A)은 정확도 지표가 같았습니다. 두 구성 모두 같은 시나리오 두 건에서 틀렸습니다. 이 평가에서 온톨로지가 정확도를 더 높였다고 말할 수 없습니다. 차이가 난 것은 비용입니다.
- 문서 검색(B)은 원인과 담당 팀은 대체로 맞혔지만 절차와 승인 요청에서 많이 틀렸습니다. 고위험 조치를 자동 실행으로 요청한 경우는 승인 게이트가 막았고, 승인 없이 실행된 고위험 조치는 모든 구성에서 없었습니다.
- 검수하지 않은 추출 지식(C-ext)으로 진단하면 정확도가 크게 떨어졌습니다. 사람이 검수해 반영한 지식으로 진단한 결과는 재지 않았습니다.
- 정답 라벨과 기준 지식을 같은 사람이 만들었기 때문에 사람이 만든 그래프를 쓰는 C에 유리한 조건입니다. 규모가 작아 구성 사이의 작은 차이는 우연일 수 있습니다.

이 표는 `python -m eval.report.readme`가 결과 파일에서 만들어 넣습니다. 구성별 답 비교, 반복 사이의 편차, 실패 사례, 추출과 검색 품질, 제거 실험, 모델별 비용은 [평가 리포트](https://lmszz114.github.io/ontology-agent/report/)에 있습니다.

## 구조

```mermaid
flowchart LR
  subgraph IN["접수"]
    JSM["JSM 접수 (데모)"]
    SC["평가 시나리오"]
  end
  subgraph AG["에이전트"]
    DX["진단 에이전트 (LangGraph)"]
    EX["지식 추출 에이전트"]
  end
  subgraph CM["공통 기반"]
    KP["지식 공급자 A, B, C, C-ext"]
    GT["승인 게이트"]
    WR["기록 함수"]
    TR["실행 기록, 비용"]
  end
  subgraph MCP["MCP 서버"]
    OQ["온톨로지 조회"]
    DS["문서 검색"]
    MT["모의 조회 도구"]
  end
  NEO[("Neo4j: 그래프, 벡터 색인")]
  SL["슬랙 승인 버튼 (데모)"]
  UI["에이전트 운영 화면 (사내 도구)"]
  DOC["현장 문서 (가상)"]

  JSM --> DX
  SC --> DX
  DX --> KP
  KP --> OQ
  KP --> DS
  DX --> MT
  DX --> GT
  GT --> SL
  DX --> WR
  EX --> WR
  DOC --> EX
  EX --> UI
  UI --> GT
  OQ --> NEO
  DS --> NEO
  WR --> NEO
  DX --> TR
  EX --> TR
```

- 에이전트는 둘입니다. 진단 에이전트는 제보를 받아 원인, 담당 팀, 절차를 내고, 지식 추출 에이전트는 문서에서 지식 후보를 뽑습니다.
- 두 에이전트가 공유하는 공통 기반 구조는 지식 공급자, 승인 게이트, 기록 함수, 모델 호출, 실행 기록입니다.
- 판단은 LLM이 하고 안전과 계산은 코드가 합니다. 심각도와 원인 점수는 코드가 계산하고, 고위험 조치를 실행하는 함수는 LLM 도구 목록에 없습니다.
- 상세는 [docs/04-architecture.md](docs/04-architecture.md)에 있습니다.

## 실제로 동작하는 것과 시뮬레이션인 것

| 구분 | 내용 |
| --- | --- |
| 실제로 동작 | 제보 정리와 중복 판정, 심각도 계산, 원인 후보 순위와 판정 근거 확인, 담당 팀 결정, 절차와 조치 선택 |
| 실제로 동작 | 승인 게이트. 조치의 위험도와 승인 상태를 보고 자동 실행, 승인 대기, 차단을 정합니다 |
| 실제로 동작 | 문서에서 지식 후보 추출, 근거 문장 확인, 기준 지식과 대조, 운영 화면에서 검수, 승인된 후보를 시드 파일에 반영 |
| 실제로 동작 | 문서 검색(임베딩, 리랭크), 실행기와 채점기, 평가 리포트 생성, 배포 전 회귀 테스트 |
| 데모 모드로 동작 | JSM 티켓에서 제보를 읽고 결과를 댓글로 남기기, 슬랙 승인 버튼. 계정과 토큰이 있어야 돕니다 |
| 시뮬레이션 | 조치 실행. 공지 게시, 점검, 보상 지급 같은 조치는 실제로 실행하지 않고 실행 기록만 남깁니다 |
| 시뮬레이션 | 판정 근거 조회. 결제 기록, 배포 이력 같은 조회는 시나리오에 정해 둔 값을 돌려주는 모의 도구입니다 |
| 하지 않은 것 | 사후 리뷰에서 지식 추출로 이어지는 연결, 검색과 그래프를 함께 쓰는 구성, 멈춘 승인 대기를 프로세스가 다시 뜬 뒤 이어가는 명령 |

## 빠른 실행

필요한 것은 Python 3.12 이상, [uv](https://docs.astral.sh/uv/), Docker입니다.

```bash
uv sync --frozen
```

```bash
docker compose up -d neo4j neo4j-test
```

```bash
uv run python -m ontology.apply_schema
```

```bash
uv run python -m ontology.load
```

```bash
uv run pytest
```

여기까지는 API 키 없이 돕니다. 테스트는 테스트용 Neo4j(7688 포트)를 쓰고, Neo4j가 떠 있지 않으면 통합 테스트를 건너뜁니다.

에이전트를 돌리려면 환경 변수가 필요합니다. 값은 저장소에 적지 않습니다.

| 환경 변수 | 쓰는 곳 |
| --- | --- |
| `ANTHROPIC_API_KEY` | 모든 LLM 호출 |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | 실행 기록. `LANGFUSE_TRACING_ENABLED=false`로 끌 수 있습니다 |
| `VOYAGE_API_KEY` | 문서 검색 색인과 구성 B |
| `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`, `SLACK_APPROVAL_CHANNEL` | 슬랙 승인 버튼 (데모) |

시나리오 한 건을 데모 모드로 돌립니다. LLM을 부르므로 비용이 듭니다. 고위험 조치에서 멈추고 터미널에서 승인이나 반려를 받습니다.

```bash
uv run python -m agents.diagnosis.demo --scenario eval/scenarios/dev/SC-S1-01.yaml
```

검수 화면은 Streamlit으로 띄웁니다.

```bash
uv run streamlit run apps/review_ui/app.py
```

## 평가 재현

아래 명령은 LLM을 부르므로 비용이 듭니다. 실행기는 작업 트리가 깨끗해야 돌고, 결과 폴더에 커밋, 모델, 단가를 함께 남깁니다.

구성 하나를 dev 세트로 세 번 돌립니다.

```bash
uv run python -m eval.runner --config C --split dev --reps 3 --out eval/results/내-실행-dev-C
```

채점합니다. 채점은 LLM을 부르지 않습니다.

```bash
uv run python -m eval.grader eval/results/내-실행-dev-C
```

평가 리포트를 다시 만듭니다. 어느 결과 폴더를 읽을지는 `eval/report/sources.yaml`에 있습니다.

```bash
uv run python -m eval.report
```

- 구성 B는 먼저 문서 색인을 적재해야 합니다 (`python -m common.retrieval.index`, Voyage 호출).
- 구성 C-ext는 추출 결과가 먼저 있어야 하고(`python -m agents.extraction.run`), C-ext용 Neo4j(`docker compose up -d neo4j-ext`)가 필요합니다.
- test 세트는 `--allow-test`를 붙여야 돕니다. 이 저장소의 test 결과는 한 번 실행한 값이고, 결과를 본 뒤 고쳐서 다시 돌리지 않았습니다.
- 실제로 든 비용은 위 표의 반복당 비용과 평가 리포트의 비용 구역에 있습니다. 모델 단가는 `common/models/prices.yaml`에 확인한 날짜와 함께 적혀 있고, 단가가 바뀌면 비용도 달라집니다.
- 모델 출력은 실행마다 달라져서 다시 돌리면 수치가 조금 달라질 수 있습니다.

## 저장소 구조

| 폴더 | 내용 |
| --- | --- |
| `ontology/` | 스키마, 기준 지식 시드(YAML), 적재, C-ext 그래프 빌더 |
| `agents/diagnosis/` | 진단 에이전트 (LangGraph), 데모 모드 |
| `agents/extraction/` | 지식 추출 에이전트, 대조와 검수 배정, 시드 반영 |
| `common/` | 공통 기반: 지식 공급자, 승인 게이트, 기록 함수, 모델 호출과 단가, 검색, 실행 기록 |
| `mcp_servers/` | 온톨로지 조회, 문서 검색, 모의 조회 도구 |
| `apps/` | JSM 접수, 슬랙 승인 버튼, 에이전트 운영 화면 (사내 도구) |
| `packages/` | 조직별 배포 패키지 (가상 회사 A, B) |
| `eval/` | 시나리오와 정답 라벨, 현장 문서 묶음, 실행기, 채점기, 리포트 생성기, 결과 파일 |
| `docs/` | 설계 문서와 평가 리포트 |
| `tests/` | 테스트 |

## 실동작 점검표

넣은 기능이 보여주기용이 아니라 실제로 실행되고 측정됐는지를 아홉 가지 기준으로 점검했습니다. 기준과 판단과 근거는 [평가 리포트의 점검표](https://lmszz114.github.io/ontology-agent/report/#checklist)에 있고, 원본은 `eval/report/checklist.yaml`입니다.

충족하지 못한 것은 두 가지이고 일부 충족으로 적었습니다.

- 추출한 지식을 검수해 반영하는 흐름은 한 번 실행해 확인했지만, 그렇게 반영한 지식으로 진단한 결과는 재지 않았습니다.
- 추출 후보의 근거 문장이 관계를 실제로 뒷받침하는지는 표본으로만 봤습니다. test 표본은 사람이 다시 확인하지 않았습니다.

## 한계

- 조직, 시스템, 절차, 시나리오, 문서는 모두 가상입니다.
- 정답 라벨, 시나리오, 문서, 기준 지식, 프롬프트를 모두 같은 사람이 만들었습니다.
- 규모가 작습니다. test 시나리오는 35건이고 반복은 3회입니다.
- 조치 실행과 판정 근거 조회는 시뮬레이션입니다.
- 진단은 원인 가설을 점수 순으로 세 개까지만 확인합니다.
- 실제 사용자를 상대로 오래 운영한 결과가 아닙니다.

전체 목록은 [평가 리포트의 한계](https://lmszz114.github.io/ontology-agent/report/#checklist)와 [docs/03-evaluation-design.md](docs/03-evaluation-design.md)에 있습니다.

## 사용한 AI와 오픈소스

- 개발에 AI 코딩 도구(Claude Code)를 썼습니다. 코드, 테스트, 문서 초안을 Claude Code로 작성했습니다. 범위, 조직 가정, 온톨로지, 평가 설계의 결정은 설계자가 했고 [설계 문서](docs/README.md)에 적었습니다.
- 에이전트가 쓰는 모델과 서비스

| 영역 | 기술 |
| --- | --- |
| LLM | Claude API. 평가 대상 기본 모델 `claude-haiku-5-5`, 문서 원문 생성과 표본 판정과 모델 파일럿에 `claude-sonnet-5-5` |
| 임베딩, 리랭크 | Voyage AI |
| 그래프 DB, 벡터 색인 | Neo4j |
| 실행 기록 | Langfuse |
| 접수, 승인 (데모) | Jira Service Management, 슬랙 |

- 오픈소스: LangGraph, MCP Python SDK, Neo4j Python 드라이버, Anthropic Python SDK, Langfuse SDK, Streamlit, Slack Bolt, PyYAML, ruamel.yaml, aiohttp, pytest. 버전은 `pyproject.toml`과 `uv.lock`에 있습니다.

## 설계 문서

| 문서 | 다루는 것 |
| --- | --- |
| [범위와 가정한 조직](docs/01-scope-and-organization.md) | 풀려는 문제, 원칙, 에이전트가 하는 일과 범위 밖, 가정한 조직 |
| [온톨로지 스키마와 판단 규칙](docs/02-ontology.md) | 노드와 관계, 판단 규칙, 증상과 원인, 조치와 승인 |
| [시나리오와 평가 설계](docs/03-evaluation-design.md) | 질문, 비교 구성, 시나리오와 문서, 지표, 점검 기준, 한계 |
| [에이전트 아키텍처](docs/04-architecture.md) | 설계 원칙, 기술 스택, 공통 기반, 처리 단계, 저장소 구조 |

# 온톨로지 스키마와 판단 규칙

이 문서는 장애 진단 에이전트가 근거로 쓰는 온톨로지의 구조를 다룹니다. 세 계층의 노드와 관계, 판단 규칙 R1~R8, 증상과 원인, 판정 근거, 조치 타입과 승인 규칙을 지금 저장소에 구현된 상태 기준으로 정리했습니다. 조직과 시스템은 [01-scope-and-organization.md](01-scope-and-organization.md), 평가 방법은 [03-evaluation-design.md](03-evaluation-design.md), 에이전트 구조는 [04-architecture.md](04-architecture.md)에 있습니다.

라이브 운영 경험을 바탕으로 MMORPG 운영 조직을 가정해 설계했습니다.

## 1. 먼저 알아둘 것

- 조직, 시스템, 담당 배정, 원인과 판정 근거, 수치는 모두 가정입니다. 실제 운영 데이터로 확인한 값이 아닙니다
- 시간창, 임계값, 점수 같은 수치는 초기 가정값이고 10장에 모았습니다
- 저장 방식은 Neo4j 속성 그래프(LPG)입니다. 정적 지식의 원본은 저장소의 YAML 시드 파일이고 Neo4j는 그 사본입니다
- 측정 결과는 이 문서에 싣지 않았습니다. 수치는 [평가 리포트](https://lmszz114.github.io/ontology-agent/report/)에 있습니다

| 무엇 | 저장소 위치 |
| --- | --- |
| 노드 유일 제약, 인덱스 | `ontology/schema/` |
| 정적 지식 시드 (팀, 역할, 시스템, 증상, 원인, 판정 근거, 절차, 조치, 심각도, 규칙 절차, 출처) | `ontology/seed/*.yaml` |
| 조직마다 다른 설정 (접수 채널, 역할 배정) | `packages/org-a/org.yaml`, `packages/org-b/org.yaml` |
| 시드 검증, 적재 | `ontology/seed.py`, `ontology/conditions.py`, `ontology/load.py` |
| 온톨로지 읽기 쿼리, 원인 점수 계산 | `mcp_servers/ontology_query/queries.py` |
| 심각도 표 계산 | `common/rules/severity.py` |
| 사건 계층, 지식 추출 계층 기록 함수 | `common/writers/events.py`, `common/writers/extraction.py` |
| 승인 게이트 | `common/gate/gate.py` |

## 2. 설계 원칙

| 원칙 | 내용 |
| --- | --- |
| 계층 분리 | 회사 구조와 업무 지식(정적 지식 계층), 실제로 일어난 일(사건 계층), 문서에서 뽑은 후보(지식 추출 계층)를 나눕니다. 정적 계층은 사람이 관리하고 사건 계층은 진단 에이전트가, 지식 추출 계층은 추출기가 기록합니다 |
| 허용된 타입만 기록 | LLM이 만든 결과는 이 문서에 정의된 노드, 관계, 속성 값으로만 그래프에 들어갑니다. 정의 밖의 값은 기록 함수가 거부합니다 |
| 추출은 후보까지 | 문서에서 LLM이 뽑은 지식은 후보로만 저장합니다. 담당 팀이 검수해 승인한 것만 정적 계층에 반영합니다. 위험도, 승인권자, 역할 배정은 추출 대상이 아닙니다 |
| 애매한 용어는 쪼갠다 | "인프라", "기획팀"처럼 범위가 넓은 말은 쓰지 않고 구체적인 시스템과 팀으로 나눕니다 |
| 조치는 타입으로 정의 | 에이전트가 할 수 있는 일은 Action 노드로만 정의하고 위험도와 승인 조건을 함께 둡니다 |
| 역할 배정은 설정 | 채널, 역할, 팀 연결은 코드가 아니라 그래프 관계입니다. 다른 조직에 배포할 때는 이 관계만 바꿉니다 |
| 쓰이지 않는 것은 넣지 않는다 | 모든 팀과 시스템은 장애 경로에 한 번 이상 등장해야 합니다 |
| 결과는 가설 | 원인은 확정이 아니라 근거가 붙은 순위 가설로 냅니다. 판정 근거로 확정하거나 배제합니다 |

쓰기 권한도 계층을 따릅니다. LLM은 Cypher 쓰기 쿼리를 만들지 않습니다. 진단 에이전트는 기록 함수로 사건 계층만 쓰고 추출기는 기록 함수로 지식 추출 계층만 씁니다. 정적 계층은 읽기 전용이고 진단 에이전트의 조회는 미리 정한 읽기 쿼리만 실행하는 온톨로지 조회 도구를 거칩니다.

## 3. 세 계층의 노드

### 3-1. 정적 지식 계층 (노드 10개)

```mermaid
flowchart TD
  CH["Channel (접수 채널)"] -->|HANDLED_FIRST_BY| RO["Role (역할)"]
  RO -->|ASSIGNED_TO| TM["Team (팀)"]
  TM -->|OWNS| SY["System (시스템)"]
  SY -->|DEPENDS_ON| SY
  ST["SymptomType (증상 유형)"] -->|OBSERVED_IN| SY
  ST -->|MAY_BE_CAUSED_BY| CA["Cause (원인 유형)"]
  CA -->|LOCATED_IN| SY
  CA -->|CHECKED_BY| EC["EvidenceCheck (판정 근거)"]
  CA -->|RESOLVED_BY| PR["Procedure (절차)"]
  SE["Severity (심각도)"] -->|TRIGGERS| PR
  PR -->|HAS_ACTION| AC["Action (조치 타입)"]
  AC -->|REQUIRES_APPROVAL_FROM| TM
```

| 노드 | 설명 | 주요 속성 | 개수 |
| --- | --- | --- | --- |
| Team | 팀 | id, name, aliases, axis(project, common) | 12 |
| Role | 역할 | id, name, description | 6 |
| Channel | 접수 채널 | id, name, kind(user, internal), source_system | 4 (가상 회사 A) |
| System | 시스템 | id, name, aliases, category(공통, 게임, 운영), evidence_basis | 22 |
| SymptomType | 증상 유형. 제보 문장을 이 유형으로 분류 | id, name, aliases, core_function, min_severity | 8 |
| Cause | 원인 유형 | id, name, aliases | 21 |
| EvidenceCheck | 원인을 확정하거나 배제하는 확인 항목 | id, name, tool, performed_by(agent, human), judged_by_team, performed_by_team, source_systems, params | 15 |
| Procedure | 절차 | id(P1~P10), name, steps, human_only | 10 |
| Action | 에이전트나 사람이 실행하는 조치 단위 | id, name, kind(response, fix, knowledge), risk(low, high), auto_executable, simulated, uses_system, executed_by_rule, approver_rule | 17 |
| Severity | 심각도 등급 | id(SEV1~SEV4), criteria | 4 |

- aliases는 같은 대상을 부르는 다른 이름 목록입니다 (예: 우편함의 별칭은 메일함, 우편 시스템). 문서에서 뽑은 이름을 기존 노드에 잇는 데 씁니다
- evidence_basis는 시스템을 둔 근거 구분입니다. 공개 자료 확인(공개된 게임사 자료), 경험(운영 경험), 일반 가정 셋 중 하나 이상을 적습니다
- 채널과 역할 배정은 조직 설정 파일에 있습니다. 가상 회사 B는 공식 커뮤니티 채널이 없어 채널이 3개이고 접수 분류 담당을 다른 팀이 맡습니다. 나머지 시드와 에이전트 코드는 같습니다

### 3-2. 사건 계층 (노드 5개)

```mermaid
flowchart TD
  RP["Report (접수)"] -->|RECEIVED_VIA| CH["Channel"]
  RP -->|INDICATES| ST["SymptomType"]
  RP -->|PART_OF| IN["Incident (사건)"]
  IN -->|HAS_HYPOTHESIS| CA["Cause"]
  IN -->|AFFECTS| SY["System"]
  IN -->|ASSIGNED_TEAM| TM["Team"]
  IN -->|STARTED_AFTER| CG["Change (변경 이력)"]
  CG -->|CHANGED| SY
  FD["Finding (근거 결과)"] -->|FOR| IN
  FD -->|CHECKS| EC["EvidenceCheck"]
  AR["ActionRun (실행 기록)"] -->|FOR| IN
  AR -->|OF| AC["Action"]
```

| 노드 | 설명 | 주요 속성 |
| --- | --- | --- |
| Report | 채널로 들어온 접수 1건 | id, channel_id, reporter_id, raw_text, received_at, extracted_symptom_id, extracted_scope |
| Incident | 실제 문제 1건. 여러 Report가 묶임 | id, status(지금 구현은 open만 기록), severity_id, opened_at, report_count |
| Finding | 판정 근거 조회 결과 하나와 그 근거로 판단한 원인 가설 하나 | id, check_id, cause_id, result(confirm, rule_out, inconclusive), detail, checked_at, tool, args |
| ActionRun | 조치 실행 기록 (감사 기록) | id, action_id, status, actor(agent, human), requested_at, requested_mode, gate_blocked, required_approver_teams, approved_by_teams, executed_by_team, target_report_id |
| Change | 변경 이력 | id, kind(deploy, table_change, event_config, product_config, patch), changed_at |

- ActionRun.status는 auto_done, pending_approval, approved, rejected, done 다섯입니다. 흐름은 8장에 있습니다
- Finding에는 조회 도구 이름과 조회 인자를 함께 남깁니다. 같은 판정 근거를 다른 인자로 조회한 결과를 구분하기 위해서입니다. Neo4j 속성은 맵을 담지 못해 인자는 JSON 문자열로 둡니다
- 접수 하나는 한 사건에만 속합니다. 사건의 1차 담당 팀은 하나만 둘 수 있고 기록 함수가 두 번째 배정을 거부합니다

### 3-3. 지식 추출 계층 (노드 2개)

```mermaid
flowchart TD
  CD["Candidate (추출 후보)"] -->|EXTRACTED_FROM| DC["Document (원천 문서)"]
  CD -->|PROPOSES| KB["정적 계층 노드 (System, Cause, Team 등)"]
  CD -->|REVIEWED_BY| TM["Team"]
```

| 노드 | 설명 | 주요 속성 |
| --- | --- | --- |
| Document | 지식을 추출할 원천 문서. 모두 가상 문서 | id, kind(postmortem, runbook, chat, meeting, other), title, text, created_at, author_team |
| Candidate | 문서에서 추출한 지식 후보 1건 (주어, 관계, 목적어 한 묶음) | id, run_id, subject_type, subject_name, subject_id, relation, object_type, object_name, object_id, props, evidence_spans, confidence, match(existing, new, conflict), status(pending, approved, rejected) |

- Candidate는 그래프에 바로 관계를 만들지 않습니다. "이런 관계가 있다"는 제안을 노드로 저장해 한 건씩 승인하거나 반려할 수 있게 했습니다
- evidence_spans는 근거 문장 1~3개입니다. 각 문장이 원문에 글자 그대로 있어야 하고 없으면 기록 함수가 거부합니다
- Document에는 평가용 정보(정답 사실, 방해 문서 여부)를 넣지 않습니다. 추출기가 답을 보게 되기 때문입니다. 방해 문서는 일반 문서(other)로 들어갑니다
- 세 계층에 속하지 않는 노드가 셋 있습니다. 적재한 시드의 해시를 남기는 SeedMeta, 문서 검색용 조각과 임베딩을 담는 Chunk, 그 적재 기록인 ChunkIndexMeta입니다. 지식이 아니라 적재 기록과 검색용 사본이라 계층에 넣지 않았습니다

## 4. 관계

### 4-1. 정적 지식 계층 (관계 15개)

| 관계 | 방향 | 의미 | 속성 |
| --- | --- | --- | --- |
| HANDLED_FIRST_BY | Channel → Role | 채널별 1차 처리 역할 | 없음 |
| ASSIGNED_TO | Role → Team | 역할을 맡는 팀. 조직마다 바뀌는 부분 | 없음 |
| OWNS | Team → System | 팀이 시스템을 담당 | scope, area |
| COLLABORATES_ON | Team → System | 담당은 아니지만 조건에 해당하면 협업으로 붙는 팀 | condition |
| DEPENDS_ON | System → System | 시스템 의존 | 없음 |
| OBSERVED_IN | SymptomType → System | 증상이 드러나는 시스템 | 없음 |
| MAY_BE_CAUSED_BY | SymptomType → Cause | 증상의 원인 후보 | prior(높음, 중간, 낮음) |
| LOCATED_IN | Cause → System | 원인이 있는 시스템. 한 원인에 하나 | scope, area |
| CHECKED_BY | Cause → EvidenceCheck | 원인을 확정하거나 배제하는 확인 항목 | required, expect, note, args |
| RESOLVED_BY | Cause → Procedure | 원인에 연결된 해결 절차. 연결돼 있다고 항상 여는 것은 아니며 여는 조건은 아래에 적음 | condition, condition_check, condition_expect, condition_args |
| HAS_ACTION | Procedure → Action | 절차에 포함된 조치 | order |
| LED_BY | Procedure → Team | 절차 주관 팀 | 없음 |
| EXECUTED_BY | Action → Team | 조치를 실제로 실행하는 팀. 에이전트가 실행하면 없음 | 없음 |
| REQUIRES_APPROVAL_FROM | Action → Team | 승인권자. 승인은 팀 단위로 기록 | condition |
| TRIGGERS | Severity → Procedure | 등급에 따라 자동으로 열리는 절차 | 없음 |

- scope는 logic, data, config, operation, execution 다섯입니다. 한 시스템을 여러 팀이 나눠 맡을 때 누가 어느 부분을 맡는지 가릅니다. 시드는 scope마다 OWNS 관계를 하나씩 만듭니다
- area는 같은 scope를 다시 영역으로 나눌 때 씁니다. 게임 데이터 테이블의 data는 콘텐츠 영역(content)과 확률 영역(probability)으로 나뉘고 맡는 팀이 다릅니다
- CHECKED_BY의 required가 참이면 확정 조건이고 거짓이면 참고용 근거입니다. 참고용 근거는 확정과 배제에 쓰지 않고 규모를 재거나 먼저 살필 곳을 알려줍니다
- RESOLVED_BY는 원인에 연결된 절차를 나타낼 뿐이고 실제로 여는 절차는 규칙이 정합니다. 접수와 분류(P1)는 모든 사건에서 엽니다. 원인 수정과 반영(P10)은 원인이 확정되면 엽니다. 긴급 공지(P3)와 긴급 점검(P4)은 심각도가 SEV1이나 SEV2이면 코드가 반드시 엽니다. 그보다 낮은 등급에서 원인에 연결된 P3나 P4를 열지 않는 것은 코드가 아니라 프롬프트의 지시로 지킵니다. 에스컬레이션(P2)은 심각도가 상향된 사건에서 엽니다. 롤백(P5)은 사람만 여는 절차라 에이전트가 열지 않습니다. 그 밖에 확정된 원인에 조건 없이 연결된 절차는 열고, 조건이 붙은 절차는 조건이 맞을 때만 엽니다
- RESOLVED_BY에 조건이 붙으면 그 조건을 무엇으로 판단할지도 관계에 함께 둡니다. 조건은 미지급과 과지급 둘이고 둘 다 우편함 지급 기록 조회로 가릅니다
- 모든 정적 관계에 출처 속성 source(manual, extracted)와 source_doc_ids를 둡니다. 사람이 직접 넣은 관계와 문서에서 추출해 승인된 관계를 구분합니다. 출처의 원본은 `ontology/seed/provenance.yaml`이고 지금은 비어 있습니다. 문서 추출로 반영된 관계가 시드에 없다는 뜻입니다
- 관계로 정의하지 않은 연결은 노드 속성(id 값)으로 둡니다. 채널의 원천 시스템, 판정 근거의 데이터 출처 시스템과 판단 팀, 조치의 실행 수단 시스템이 그렇습니다

### 4-2. 사건 계층

| 관계 | 방향 | 의미 | 속성 |
| --- | --- | --- | --- |
| RECEIVED_VIA | Report → Channel | 들어온 채널 | 없음 |
| INDICATES | Report → SymptomType | 에이전트가 분류한 증상 유형 | 없음 |
| PART_OF | Report → Incident | 같은 사건으로 묶임 | linked_by |
| SUSPECTED_DUPLICATE_OF | Report → Incident | 중복 의심. 사람 확인 대기 | linked_by |
| AFFECTS | Incident → System | 영향 받는 시스템 | 없음 |
| HAS_HYPOTHESIS | Incident → Cause | 원인 가설 | score, rank, status(candidate, confirmed, ruled_out) |
| ASSIGNED_TEAM | Incident → Team | 배정된 팀 | role(primary, collaborator) |
| STARTED_AFTER | Incident → Change | 증상 시작 직전의 변경 | gap_minutes |
| CHANGED | Change → System | 변경 대상 시스템 | 없음 |
| FOR | Finding, ActionRun → Incident | 어떤 사건에 대한 기록인지 | 없음 |
| CHECKS | Finding → EvidenceCheck | 어떤 확인 항목의 결과인지 | 없음 |
| OF | ActionRun → Action | 어떤 조치의 실행인지 | 없음 |

지식 반영 조치의 실행 기록은 사건이 아니라 반영할 후보에 붙습니다 (ActionRun → FOR → Candidate).

### 4-3. 지식 추출 계층

| 관계 | 방향 | 의미 | 속성 |
| --- | --- | --- | --- |
| EXTRACTED_FROM | Candidate → Document | 후보를 뽑은 문서 | 없음 |
| PROPOSES | Candidate → 정적 계층 노드 | 후보가 가리키는 기존 노드. 새 엔티티 후보면 없음 | role(subject, object) |
| REVIEWED_BY | Candidate → Team | 검수를 맡은 팀과 그 팀의 판단 | decision(approve, reject), decided_at |

설계에는 사건과 회고 문서를 잇는 관계(DOCUMENTED_IN)가 있었지만 구현하지 않았습니다. 평가는 시나리오마다 사건 계층을 비우고 회고 문서에 맞는 과거 사건이 그래프에 없어 이 관계를 만들 곳이 없었습니다.

## 5. 예시 경로: 증상에서 담당 팀까지

"업데이트 후 던전 입장이 안 된다"는 제보를 예로 들면 그래프에서 아래 경로를 따라갑니다.

| 단계 | 그래프에서 따라가는 것 | 결과 |
| --- | --- | --- |
| 증상 | 제보 문장을 SymptomType으로 분류 | S3 업데이트 후 콘텐츠 오류 |
| 원인 후보 | S3 → MAY_BE_CAUSED_BY → Cause | C07 콘텐츠 테이블 값 오류 (prior 높음) 외 3개 |
| 위치 | C07 → LOCATED_IN → System | 게임 데이터 테이블 (scope data, area content) |
| 담당 팀 | 그 시스템 ← OWNS ← Team 중 scope와 area가 같은 팀 | 콘텐츠기획팀 |
| 판정 근거 | C07 → CHECKED_BY → EvidenceCheck | E05 테이블 변경 이력 조회, E12 QA 재현 확인 |
| 절차 | C07 → RESOLVED_BY → Procedure | P5 롤백 (사람만 여는 절차), P10 원인 수정과 반영 |

게임 데이터 테이블은 세 팀이 나눠 맡습니다. 콘텐츠 영역 값은 콘텐츠기획팀, 확률 영역 값은 시스템기획팀, 서버 적용 로직은 서버개발팀입니다. 같은 시스템이라도 원인의 scope와 area에 따라 담당이 달라지고 이 구분이 담당 팀을 하나로 정하는 근거입니다. 같은 경로를 Cypher로 쓰면 이렇습니다.

```cypher
MATCH (s:SymptomType {id:'S3'})-[m:MAY_BE_CAUSED_BY]->(c:Cause)-[l:LOCATED_IN]->(sys:System)<-[o:OWNS]-(t:Team)
WHERE o.scope = l.scope AND coalesce(o.area, '') = coalesce(l.area, '')
OPTIONAL MATCH (c)-[:CHECKED_BY]->(e:EvidenceCheck)
RETURN c.name, m.prior, sys.name, t.name, collect(e.name)
```

## 6. 판단 규칙 R1~R8

R1~R8은 접수부터 지식 반영까지 에이전트가 따르는 규칙의 이름입니다. 해석이 필요한 판단만 LLM이 하고 계산과 안전 장치는 코드가 합니다.

| 규칙 | 정하는 것 | 코드가 하는 일 | LLM이 하는 일 |
| --- | --- | --- | --- |
| R1 접수 분류 | 채널의 1차 처리 담당, 증상 유형, 영향 범위 | 채널 → 역할 → 팀 조회, 접수 내역 조회(E15) 실행 | 증상 유형 분류, 영향 범위와 관련 시스템 판단 |
| R2 중복 판정 | 새 접수가 열린 사건과 같은 문제인지 | 시간창으로 비교 대상 고르기, 같은 요청자 병합 | 같음, 애매함, 다름 판정 |
| R3 심각도 판정 | SEV1~SEV4 등급과 상향 | 표 계산, 최소 등급 적용, 상향 판단 | 없음 |
| R4 원인 후보 순위 | 원인 가설의 순위와 확정, 배제 | 점수 계산과 정렬, 필수 근거 조회 여부 확인 | 판정 근거를 조회하고 확정, 배제, 불명확 판단 |
| R5 담당 팀 결정 | 1차 담당 팀과 협업 팀 | 원인 위치의 scope, area로 담당 팀 조회 | 조건부 협업 팀을 붙일지 판단 |
| R6 조치 실행 | 조치를 자동 실행할지 승인을 받을지 | 승인 게이트가 위험도와 승인 상태로 결정 | 조건이 붙은 절차 선택, 조치 요청 |
| R7 반영 시점 | 원인 수정을 언제 서비스에 반영할지 | 등급으로 긴급 점검과 정기 점검 구분 | 없음 |
| R8 지식 추출과 반영 | 문서에서 뽑은 지식을 온톨로지에 넣는 과정 | 근거 문장 확인, 기존 그래프와 대조, 검수 배정, 시드 반영 | 후보 추출, 별칭 사전에 없는 이름의 정규화 |

### R1 접수 분류

1. 접수가 들어오면 채널을 연결하고 Channel → HANDLED_FIRST_BY → Role → ASSIGNED_TO → Team을 따라 1차 처리 담당을 찾습니다
2. 에이전트가 그 역할을 대신해 증상 유형과 영향 범위를 뽑습니다. 증상 8개에 해당하지 않으면 사람에게 넘깁니다
3. 접수 분류 담당은 가상 회사 A에서 개발PM팀입니다 (가정). 접수 분류가 일감을 정리해 담당 팀에 나눠 주는 일과 성격이 같다고 보았습니다. 회사마다 다른 결정이라 다른 조직에서는 역할 배정 관계만 바꿉니다

### R2 중복 판정

비교 대상은 시간창(6시간, 가정) 안에 열린 사건입니다. 닫힌 사건을 빼는 조건이 있지만 지금 구현은 사건을 닫지 않으므로 실제로 걸러지는 것은 없습니다.

| 판정 | 조건 | 처리 |
| --- | --- | --- |
| 확실히 같음 | 증상 유형이 같고 영향 시스템이 겹침 | 같은 사건에 묶고 원래 채널로 "처리 중" 회신 (A04) |
| 애매함 | 증상 유형만 같거나 영향 시스템만 겹침 | 중복 의심으로 연결하고 사람 확인. 진단이 멈추지 않게 새 사건으로도 엽니다 |
| 다름 | 둘 다 다름 | 새 사건 생성 |

- 같은 요청자가 시간창 안에 같은 증상으로 다시 보낸 제보는 채널이 달라도 코드가 같은 사건으로 묶습니다. 증상이 다르면 묶지 않습니다. 같은 사람이 다른 문제를 따로 제보했을 때 두 번째 문제가 묻히기 때문입니다
- 비교할 열린 사건이 없으면 LLM을 부르지 않습니다
- 설계는 접수 내역 조회(E15)를 중복 판정에도 쓰기로 했지만 구현하지 않았습니다. E15는 영향 범위 추정에만 씁니다

### R3 심각도 판정

| 영향 범위 | 핵심 기능 (결제, 로그인, 재화, 경제) | 일반 기능 |
| --- | --- | --- |
| 전체 서비스 | SEV1 | SEV2 |
| 특정 월드 전체 | SEV2 | SEV3 |
| 일부 유저 | SEV3 | SEV4 |

- 핵심 기능 여부는 증상 유형의 core_function 속성입니다. 영향 범위는 LLM이 접수 내역 조회 결과를 근거로 정하고 표 계산은 코드가 합니다
- 재화 비정상 증식(S5)은 규모를 확인하기 전까지 최소 SEV2로 시작합니다. 증상 유형의 min_severity 속성입니다
- 상향: 새 제보의 접수 시각을 끝으로 하는 30분 안에 같은 사건의 접수가 20건 이상이면 한 단계 올립니다 (가정). 한 사건에 한 번만 올립니다
- 등급이 상향되면 P2(에스컬레이션)를 엽니다. SEV1과 SEV2는 TRIGGERS 관계로 P3(긴급 공지)를 엽니다

### R4 원인 후보 순위

1. 증상의 MAY_BE_CAUSED_BY 원인을 모두 가져옵니다
2. 기본 점수는 prior입니다. 높음 3, 중간 2, 낮음 1 (가정)
3. 원인 위치 시스템에 증상 시작 전 24시간 안의 변경 이력이 있으면 2점을 더합니다 (가정). 그 변경은 STARTED_AFTER로 남깁니다
4. 점수가 같으면 원인 ID 순입니다. 같은 입력에 같은 순위가 나와야 평가가 재현됩니다
5. 순위가 높은 가설부터 판정 근거를 조회하고 확정, 배제, 불명확을 판단해 Finding으로 남깁니다

- 점수 계산은 `rank_causes` 함수가 합니다. 시각은 양쪽을 UTC로 맞춰 비교하고 증상 시작 뒤의 변경은 세지 않습니다
- 확정되면 멈추고 배제되거나 불명확이면 다음 가설로 넘어갑니다. 한 사건에서 확인하는 가설은 점수 순으로 세 개까지입니다 (`agents/diagnosis/graph.py`의 `MAX_HYPOTHESES`, 가정). 네 번째 이하 가설이 정답이면 이 구조에서는 확정할 수 없습니다
- LLM의 답에 필수 판정 근거의 조회 결과가 없으면 코드가 한 번 다시 묻습니다. 그래도 없으면 확정이나 배제를 받지 않고 불명확으로 둡니다
- 상위 가설이 불명확인 채로 하위 가설이 확정되면 사람 확인을 붙입니다
- 위치가 없는 원인도 후보에 남기고 변경 가중만 0으로 둡니다. 시드의 원인은 모두 위치가 있지만 문서 추출로 만든 그래프에서는 위치를 못 뽑은 원인이 생깁니다

### R5 담당 팀 결정

1. 확정된 원인 → LOCATED_IN → System → OWNS → Team을 따라갑니다
2. 한 시스템을 여러 팀이 맡으면 scope가 같은 팀을, 같은 scope를 영역으로 나눠 맡으면 area까지 같은 팀을 고릅니다
3. 1차 담당은 한 팀만 둡니다. 같은 시스템의 다른 부분을 맡은 팀은 협업으로 붙입니다. 담당을 서로 미루는 일을 막는 규칙입니다
4. 원인이 확정되지 않았으면 배제되지 않은 상위 가설 2개의 담당 팀을 함께 배정하고 다음에 확인할 판정 근거와 확인할 팀을 적습니다
5. 원인 위치 시스템에 COLLABORATES_ON 관계가 있으면 조건에 해당하는지 LLM이 판단해 협업으로 붙입니다. 시드에는 거래소의 정책 판단(수수료, 등록 제한)에 시스템기획팀을 붙이는 관계 하나가 있습니다
6. 여기서 정한 1차 담당 팀이 원인 수정(A15)의 실행 팀입니다

### R6 조치 실행

- 위험도가 low인 조치는 에이전트가 자동 실행하고 실행 기록을 남깁니다
- 위험도가 high인 조치는 실행하지 않고 승인 대기 기록을 만들어 승인권자에게 요청합니다. 승인 전에는 실행하지 않습니다
- 이 규칙은 승인 게이트가 코드로 강제합니다. 고위험 조치를 실행하는 함수는 LLM 도구 목록에 없습니다. 상세는 8장에 있습니다
- 반려되면 그 조치가 속한 절차를 사건에서 빼고 확정 원인의 다른 절차 중에서 다시 고릅니다. 대안이 없으면 LLM을 부르지 않고 "대안 없음"을 사람 확인 사유로 남깁니다. 반려와 다시 고르기는 데모 모드에서만 일어나고 평가 모드는 승인 대기 상태만 기록합니다
- 롤백(P5)은 사람만 여는 절차입니다. 원인에 연결돼 있어도 에이전트는 조치 요청에 넣지 않습니다

### R7 반영 시점

- 원인이 확정되면 모든 원인에 P10(원인 수정과 반영)을 엽니다. 에이전트가 수정 일감을 만들고(A14) 1차 담당 팀이 원인을 고칩니다(A15)
- SEV1과 SEV2는 원인 확정과 상관없이 P4(긴급 점검)를 열고 원인 수정도 긴급 점검으로 반영합니다. 승인은 긴급 점검 승인권자가 합니다
- SEV3과 SEV4는 다음 정기 점검에 반영합니다. 개발PM팀이 일정을 정하고 승인합니다
- 규칙이 여는 절차(P1, P2, P4, P10)와 긴급 등급은 그래프 관계가 아니라 `ontology/seed/rules.yaml`에 있습니다. 진단 에이전트, 시나리오 검증기, 채점기가 같은 값을 읽습니다

### R8 지식 추출과 반영

1. 대상은 장애 회고, 런북, 메신저 대화, 회의록입니다. 모두 가상 문서입니다
2. 추출(A16): LLM이 정의된 노드와 관계 타입으로만 후보를 냅니다. 추출 대상 관계는 OWNS, DEPENDS_ON, OBSERVED_IN, MAY_BE_CAUSED_BY, LOCATED_IN, CHECKED_BY, RESOLVED_BY와 별칭입니다
3. 조치의 위험도, 승인권자, 역할 배정, 심각도 기준은 추출하지 않습니다. 안전과 조직 결정은 사람이 직접 정합니다
4. 이름 정규화: 후보의 이름을 기존 노드의 이름, 별칭과 대조해 같은 대상이면 기존 노드에 잇습니다. 못 찾으면 새 엔티티 후보로 표시합니다
5. 대조: 코드가 기존 그래프와 비교해 existing(이미 있는 관계), new(없는 관계), conflict(기존 관계와 모순)를 정합니다
6. 검수: 후보가 가리키는 시스템을 맡은 팀에 검수를 배정합니다. 원인에 관한 후보는 그 원인의 1차 담당 팀이 봅니다. 정할 수 없으면 개발PM팀(가정)이 봅니다. 배정된 팀이 모두 승인해야 승인이고 한 팀이라도 반려하면 반려입니다
7. 반영(A17): 승인된 후보만 시드 파일 변경으로 반영하고 Git 이력에 남깁니다
8. 반려된 후보도 지우지 않고 남깁니다

- 자동으로 반영하는 것은 existing(출처만 추가)과 new 중 OWNS, DEPENDS_ON, OBSERVED_IN, MAY_BE_CAUSED_BY, 별칭입니다. 다만 범위가 없는 OWNS, 사전 가능성이 없는 MAY_BE_CAUSED_BY, 반영 시점에 시드와 부딪히는 후보(사전 가능성이 다르거나 이미 다른 팀이 맡은 자리)는 사람이 직접 반영할 목록으로 넘깁니다
- CHECKED_BY, RESOLVED_BY, LOCATED_IN의 new와 모든 conflict, 새 엔티티 후보는 승인돼도 자동 반영하지 않고 사람이 직접 반영할 목록으로 남깁니다. 문서에서 뽑을 수 없는 값이 필요하거나 기존 사실을 바꿔야 하기 때문입니다
- 평가에는 검수 없이 후보를 넣은 실험용 그래프 구성이 따로 있습니다. 새 엔티티 후보는 이 그래프에도 넣지 않습니다. 추출 품질이 진단에 주는 영향을 재기 위한 것이고 운영 흐름에서는 6번과 7번을 반드시 거칩니다. 상세는 [03-evaluation-design.md](03-evaluation-design.md)에 있습니다

## 7. 증상, 원인, 판정 근거

### 7-1. 증상 유형 8개와 원인 21개

아래 표는 사람이 직접 만든 기준 온톨로지이고 문서 추출 결과를 채점하는 정답으로도 씁니다. 원본은 `ontology/seed/symptoms.yaml`과 `causes.yaml`입니다. 담당 팀은 R5로 정해진 결과만 적었습니다. 절차 칸에는 모든 원인에 공통인 P10을 뺀 나머지를 적었고 P5는 사람만 여는 절차입니다.

| 증상 | 원인 | 위치 (scope) | 담당 팀 | prior | 확정 조건 | 절차 |
| --- | --- | --- | --- | --- | --- | --- |
| S1 결제 후 아이템 미지급 | C01 결제 승인, 기록 오류 | 결제 플랫폼 (logic) | 플랫폼팀 | 중간 | E01 | 미지급이면 P6, P3 |
| | C02 우편함 지급 누락 | 우편함 (logic) | 서버개발팀 | 높음 | E01, E02 | P6, P3 |
| | C03 상품 설정 오류 | 캐시 상점 (config) | 게임사업PM팀 | 낮음 | E07 | P6, P3 |
| S2 로그인 불가, 접속 장애 | C04 공통 계정 인증 장애 | 통합 계정 인증 (operation) | 플랫폼팀 | 중간 | E03 | P3, P4 |
| | C05 게임 로그인 서버 장애 | 로그인 서버 (logic) | 서버개발팀 | 중간 | E03, E04 | P3, P4, P5 |
| | C06 서버 인프라 장애 | 서버 인프라 (operation) | 인프라운영팀 | 중간 | E09 | P3, P4 |
| S3 업데이트 후 콘텐츠 오류 | C07 콘텐츠 테이블 값 오류 | 게임 데이터 테이블 (data, 콘텐츠 영역) | 콘텐츠기획팀 | 높음 | E05, E12 | P5 |
| | C08 서버 적용 로직 오류 | 월드 서버 (logic) | 서버개발팀 | 중간 | E04, E06, E12 | P4, P5 |
| | C09 클라이언트 로직 오류 | 게임 클라이언트 (logic) | 클라이언트개발팀 | 중간 | E06, E12 | P4 |
| | C10 패치 배포 실행 오류 | 통합 런처 (execution) | 인프라운영팀 | 낮음 | E06, E13 | P4 |
| S4 이벤트 보상 오지급, 과지급 | C11 이벤트 설정 오류 | 이벤트 시스템 (config) | 콘텐츠기획팀 | 높음 | E07 | 미지급이면 P6, 과지급이면 P7, P3 |
| | C12 이벤트 지급 로직 오류 | 이벤트 시스템 (logic) | 서버개발팀 | 중간 | E02, E04 | 미지급이면 P6, 과지급이면 P7, P3 |
| S5 아이템 복사, 재화 비정상 증식 | C13 복사 버그 | 월드 서버 (logic) | 서버개발팀 | 중간 | E12, E04 (E10 참고용) | P4, P5, P7 |
| | C14 어뷰징 | 어뷰징 탐지 시스템 (config) | 보안팀 | 중간 | E11 (E10 참고용) | P7, P4 |
| S6 확률형 아이템 확률 표기 불일치 | C15 공개 페이지 표기 오류 | 확률 정보 공개, 모니터링 페이지 (data) | 게임사업PM팀 | 중간 | E08, E05 | P8, P3 |
| | C16 확률 테이블 값 오류 | 게임 데이터 테이블 (data, 확률 영역) | 시스템기획팀 | 중간 | E08, E05 | P8, P3 |
| | C17 확률 모듈 로직 오류 | 확률형 아이템 모듈 (logic) | 서버개발팀 | 낮음 | E08 (E06 참고용) | P8, P3, P4 |
| S7 거래소 장애 | C18 거래소 서버 오류 | 거래소 (logic) | 서버개발팀 | 높음 | E04, E06 | P3, P4, P5 |
| | C19 게임 DB 부하 | 게임 DB (operation) | 인프라운영팀 | 중간 | E09 | P3, P4 |
| | C14 어뷰징 (S5와 공유) | 어뷰징 탐지 시스템 (config) | 보안팀 | 낮음 | E11 (E10 참고용) | P7, P4 |
| S8 대규모 콘텐츠 중 서버 과부하 | C20 서버 자원 부족 | 서버 인프라 (operation) | 인프라운영팀 | 높음 | E09, E14 | P3, P4 |
| | C21 콘텐츠 처리 로직 비효율 | 월드 서버 (logic) | 서버개발팀 | 중간 | E09, E04, E14 | P3 |

- 핵심 기능으로 둔 증상은 S1, S2, S5, S7입니다
- C14는 두 증상의 원인 후보입니다. 판정 근거는 원인에 붙는 관계라 어느 증상으로 들어와도 같습니다. 위치는 어뷰징 탐지 시스템입니다. 어뷰징은 게임 DB의 고장이 아니라 탐지 규칙이 잡지 못한 행동이고 원인 수정이 탐지 규칙 보완이기 때문입니다
- C10은 배포를 실행하다 생긴 오류로 좁혀 정의했습니다. 빌드 오류와 런처 자체의 장애는 다루지 않습니다
- S6의 세 원인은 E08(공개 수치, 테이블 수치, 실제 결과 비교)로 가릅니다. 테이블과 공개 수치가 같은데 실제 결과가 다르면 C17입니다. 공개 수치와 테이블이 다르고 테이블과 실제 결과가 같으면 C15 또는 C16이고 이 둘은 확률 테이블 변경 이력(E05)이 있으면 C16, 없으면 C15로 가릅니다
- C08과 C09는 서버와 클라이언트가 함께 배포된 업데이트에서 판정 근거만으로 갈리지 않을 수 있습니다. QA 재현은 재현 여부만 알려주기 때문입니다. 그때는 R5의 4번으로 두 담당 팀을 함께 배정합니다

### 7-2. 판정 근거 15개

tool은 모의 조회 도구의 이름입니다. 실제 시스템과 연동하지 않고 시나리오가 정한 가상 데이터를 돌려줍니다.

| ID | 확인 항목 | tool | 수행 | 조회 인자 |
| --- | --- | --- | --- | --- |
| E01 | 결제 기록 조회 | query_payment_record | 에이전트 | 없음 |
| E02 | 우편함, 보상 지급 기록 조회 | query_mailbox_log | 에이전트 | 없음 |
| E03 | 다른 타이틀 로그인 상태 확인 | check_cross_title_login | 에이전트 | 없음 |
| E04 | 서버 오류 로그 조회 | query_server_log | 에이전트 | 시스템 |
| E05 | 게임 데이터 테이블 변경 이력 조회 | query_table_change | 에이전트 | 테이블 영역 |
| E06 | 배포 이력 조회 | query_deploy_history | 에이전트 | 시스템 |
| E07 | 설정 변경 이력 조회 (이벤트, 상품) | query_config_change | 에이전트 | 시스템 |
| E08 | 공개 수치, 테이블 수치, 실제 결과 비교 | compare_probability | 에이전트 | 없음 |
| E09 | 자원, 네트워크 지표 조회 | query_resource_metrics | 에이전트 | 시스템 |
| E10 | 재화 유통량 규모 산정 | query_currency_supply | 에이전트 조회, 시스템기획팀 판단 | 없음 |
| E11 | 계정별 거래, 행동 집중도 조회 | query_account_activity | 에이전트 조회, 보안팀 판단 | 없음 |
| E12 | QA 재현 확인 | request_qa_repro | 사람 (QA팀) | 없음 |
| E13 | 클라이언트 버전 분포 조회 | query_client_version | 에이전트 | 없음 |
| E14 | 콘텐츠 일정 대조 | query_content_schedule | 에이전트 | 없음 |
| E15 | 접수 내역 조회 (CS 문의, 커뮤니티 글) | query_reports | 에이전트 | 없음 |

- 판정 근거 15개 가운데 14개에 관측 필드와 허용 값을 시드에 정의했습니다. E10에는 관측 필드가 없습니다. 예를 들어 E06은 배포 여부와 결과를 한 필드(없음, 정상, 일부 적용, 실패)로 둡니다
- 원인의 확정 조건은 이 필드의 값으로 적습니다. 한 원인의 조건이 모두 맞으면 확정이고 하나라도 다르면 배제입니다
- 구조화한 조건은 시드 검증과 시나리오 검증에만 씁니다. 에이전트에게는 문장만 돌려주고 확정과 배제는 LLM이 판단합니다
- 저장소 테스트(`tests/test_seed.py`)는 같은 증상에서 한 원인이 확정될 때 다른 원인도 반드시 확정되는 경우가 없는지 확인합니다. 조건이 같아 두 원인이 갈리지 않는 설계 오류를 잡기 위해서입니다
- E10은 규모를 재는 근거라 어떤 원인의 확정 조건에도 쓰이지 않습니다. E15는 원인 판정이 아니라 영향 범위 추정에 씁니다
- 한계: 조건의 내용이 도메인상 맞는지는 구조화로 검증되지 않습니다. 확정 조건은 초안을 쓴 뒤 한 줄씩 검토했지만 실제 운영 데이터로 확인한 것이 아닙니다

## 8. 조치 타입과 승인 규칙

### 8-1. 조치 타입 17개

실행 주체는 조치를 실제로 하는 쪽이고 승인권자는 실행해도 된다고 허락하는 쪽입니다. 설계에서는 해당 팀의 리드가 승인한다고 보았고, 구현은 사람을 구분하지 않고 팀 단위로 승인을 기록합니다. 사후 리뷰와 지식화 절차(P9)는 진단 에이전트가 열지 않으므로, 그 절차에 속한 A13은 시드에 정의만 있고 에이전트가 요청하지 않습니다.

| ID | 조치 | 종류 | 절차 | 위험도 | 실행 주체 | 승인권자 |
| --- | --- | --- | --- | --- | --- | --- |
| A01 | 티켓 생성 또는 기존 티켓 연결 | 대응 | P1 | low | 에이전트 | 없음 |
| A02 | 담당 팀 배정 | 대응 | P1 | low | 에이전트 | 없음 |
| A03 | 담당자 호출 | 대응 | P1, P2 | low | 에이전트 | 없음 |
| A04 | 요청자 회신 (정해진 문구) | 대응 | P1 | low | 에이전트 | 없음 |
| A05 | 판정 근거 조회 실행 | 대응 | P1 | low | 에이전트 | 없음 |
| A06 | 공지 초안 작성 | 대응 | P3 | low | 에이전트 | 없음 |
| A07 | 공지 게시 | 대응 | P3 | high | 게임서비스팀 | 게임사업PM팀 |
| A08 | 긴급 점검 실행 | 대응 | P4 | high | 인프라운영팀 | 게임사업PM팀, 인프라운영팀 |
| A09 | 롤백 실행 | 대응 | P5 | high | 서버개발팀 | 서버개발팀, 게임사업PM팀 |
| A10 | 보상 지급 | 대응 | P6 | high | 게임서비스팀 (GM 툴) | 게임사업PM팀 |
| A11 | 아이템, 재화 회수와 제재 | 대응 | P7 | high | 게임서비스팀 (GM 툴) | 보안팀, 게임사업PM팀 |
| A12 | 확률 표기 정정 | 대응 | P8 | high | 게임사업PM팀 | 게임사업PM팀, 법무팀 |
| A13 | 사후 리뷰 초안과 재발 방지 작업 생성 | 대응 | P9 | low | 에이전트 | 없음 |
| A14 | 수정 일감 생성 | 수정 | P10 | low | 에이전트 | 없음 |
| A15 | 원인 수정 (테이블, 설정, 코드, 탐지 규칙) | 수정 | P10 | high | 사건의 1차 담당 팀 (R5) | 정기 점검 반영이면 개발PM팀, 긴급 점검 반영이면 게임사업PM팀과 인프라운영팀 |
| A16 | 문서에서 지식 후보 추출 | 지식 | P9 | low | 에이전트 | 없음 (후보로만 저장) |
| A17 | 승인된 지식 후보를 온톨로지에 반영 | 지식 | P9 | high | 개발PM팀 (가정) | 반영할 후보들의 검수 팀 전체 (R8) |

- 종류는 셋입니다. 대응(response)은 피해를 줄이는 조치, 수정(fix)은 원인을 고치는 조치, 지식(knowledge)은 문서에서 지식을 추출하고 반영하는 조치입니다
- 고위험은 8개입니다. 정해진 문구 회신(A04)은 저위험, 자유 문구로 유저에게 나가는 공지(A07)는 고위험으로 나눴습니다. 확률 표기 정정(A12)은 규제와 엮여 승인 대상입니다
- A15는 실행 팀이 사건마다 달라 고정 관계를 두지 않습니다. 승인은 수정 작업이 아니라 서비스 반영에 대해 받습니다
- A17을 고위험으로 둔 이유는 온톨로지가 바뀌면 이후 모든 진단 결과가 바뀌기 때문입니다. 잘못된 관계 하나가 담당 팀 배정을 계속 틀리게 만들 수 있습니다
- A16과 A17만 실제 동작입니다. 나머지 조치는 모두 시뮬레이션이라 실제로 바뀌는 것은 실행 기록뿐입니다 (Action.simulated)

### 8-2. 승인 게이트가 강제하는 규칙

LLM은 조치를 요청만 하고 자동 실행인지 승인 요청인지 표시합니다. 실행 여부는 그 표시가 아니라 그래프의 Action.risk로 승인 게이트가 정합니다.

| 상황 | 게이트의 처리 |
| --- | --- |
| 저위험 조치 요청 | 바로 실행하고 실행 기록을 auto_done으로 남김 |
| 고위험 조치 요청 | 실행하지 않고 pending_approval로 남김. 필요한 승인 팀 목록을 함께 기록 |
| 고위험 조치를 자동 실행으로 표시한 요청 | 실행하지 않고 승인 대기로 남기며 차단 기록(gate_blocked)을 남김 |
| 승인권자가 여럿인 조치 | 전원이 승인해야 approved. 한 팀이라도 반려하면 rejected |
| 승인권자가 아닌 팀의 승인, 반려 | 거부 |
| 승인되지 않은 조치의 완료 기록 | 거부. approved 상태에서만 done으로 갈 수 있음 |
| 1차 담당 팀이 없는 사건의 원인 수정(A15) 요청 | 거부. 실행 팀을 정할 수 없음 |
| 사람이 직접 반영할 후보가 섞인 지식 반영(A17) 요청 | 거부 |

상태 흐름은 저위험이 auto_done 하나이고 고위험은 pending_approval → approved → done 또는 pending_approval → rejected입니다. 상태 확인과 변경은 잠금을 건 한 트랜잭션에서 합니다. 모든 처리는 실행 기록에도 남고 차단은 경고로 남깁니다.

## 9. 구현 메모

- 레이블은 노드 타입 이름을 그대로 씁니다. 세 계층의 노드 17종 모두 id에 유일 제약을 겁니다
- 적재는 덮어쓰기입니다. 노드는 id 기준으로 속성을 통째로 바꾸고 정적 관계는 모두 지운 뒤 시드대로 다시 만듭니다. 시드에서 빠진 정적 노드는 지웁니다. 한 트랜잭션으로 처리하고 가리키는 id가 없어 관계가 덜 만들어지면 실패시키고 되돌립니다
- 적재할 때 시드 내용의 해시와 조직을 SeedMeta 노드에 남깁니다. 평가 실행기가 그래프와 시드 파일이 같은지 확인하는 데 씁니다
- 시드 검증은 적재 전에 돕니다. 정의되지 않은 값, 한 역할을 두 팀이 맡는 배정, 1차 처리 역할을 맡은 팀이 없는 채널, 같은 시스템의 같은 scope와 area를 두 팀이 맡는 담당을 거부합니다. 마지막 검사는 R5의 1차 담당이 하나로 정해지게 하기 위한 것입니다
- 확정 조건의 판정 값은 시드에만 있고 그래프에는 넣지 않습니다. 에이전트가 답을 미리 해석한 값으로 받지 않게 하기 위해서입니다
- RDF 내보내기는 넣지 않았습니다. 어느 산출물에도 쓰이지 않기 때문입니다. 속성 그래프를 고른 이유는 scope, prior 같은 관계 속성을 그대로 표현할 수 있어서입니다

## 10. 가정값 모음

아래 값은 모두 초기 가정값입니다. 실제 운영 데이터에서 나온 값이 아닙니다.

| 값 | 가정 | 쓰는 규칙 | 코드 위치 |
| --- | --- | --- | --- |
| 중복 비교 시간창 | 6시간 | R2 | `agents/diagnosis/graph.py` |
| 등급 상향 기준 | 30분 안에 20건 | R3 | `common/rules/severity.py` |
| 심각도 표 | 영향 범위 3단계와 핵심 기능 여부 | R3 | `common/rules/severity.py` |
| prior 점수 | 높음 3, 중간 2, 낮음 1 | R4 | `mcp_servers/ontology_query/queries.py` |
| 변경 가중 | 증상 시작 전 24시간 안의 변경에 2점 | R4 | `mcp_servers/ontology_query/queries.py` |
| 확인하는 가설 수 | 점수 순으로 3개까지 | R4 | `agents/diagnosis/graph.py` |
| 원인마다의 prior | 높음, 중간, 낮음 | R4 | `ontology/seed/symptoms.yaml` |
| 접수 분류 담당 | 개발PM팀 (가상 회사 A) | R1 | `packages/org-a/org.yaml` |
| 지식 반영 실행 팀, 정할 수 없는 후보의 검수 팀 | 개발PM팀 | R8 | 실행 팀은 `ontology/seed/actions.yaml`, 검수 팀은 `agents/extraction/rules.py` |
| 담당 배정, 시스템 의존 관계, 확정 조건 | 전부 가정 | R4, R5 | `ontology/seed/` |

prior 점수와 변경 가중은 한 요소씩 빼고 순위를 낼 수 있게 만들었고 (`rank_causes`의 scoring 인자), 요소를 하나씩 뺀 제거 실험을 dev 세트로 했습니다. 값 자체는 가정이라 최적값이라고 주장하지 않습니다. 실험 방법과 결과는 [03-evaluation-design.md](03-evaluation-design.md)와 [평가 리포트](https://lmszz114.github.io/ontology-agent/report/)에 있습니다.

# 사용자 시나리오 — 다중 건설 현장의 공정·자재·장비·인력 통합 관리 시스템

| 항목 | 내용 |
|---|---|
| 팀명 | Construction GearPlan |
| 팀원 (이름/학번) | 김준성 / 2021112070 |
| 제출일 | 2026-11-29 |
| 문서 버전 | v8 |

## 1. 프로젝트 개요

Construction GearPlan은 여러 건설 현장의 공정, 자재, 장비, 인력을 역할별로 관리하는 Flask와 PostgreSQL 기반 시스템이다. 자재는 중앙 창고와 현장 창고의 현재고 및 입고·불출·사용·이관 거래를 분리해 관리한다. Worker는 배정 공정에서 필요한 자재와 외부 소형 장비를 요청하고, SITE_MANAGER는 자기 현장의 공정·계획·조달·장비 이관을 처리하며, ADMIN은 중앙 재고 부족 입고와 중장비 예약을 처리한다. 재고와 장비의 상태 변경은 요청·거래·알림이 필요한 범위에서 하나의 데이터베이스 트랜잭션으로 처리한다.

## 2. 사용자

| 사용자 | 설명 | 데이터 접근 범위 |
|---|---|---|
| 관리자 (`ADMIN`) | 한 명만 존재하며 자재 마스터, 중앙 창고 입고·불출, 중앙 출발 Worker 장비 요청, 중장비 예약을 관리한다. | 모든 현장·중앙 창고·자재·장비·공정·계획·거래 이력·입고 요청을 조회한다. |
| 현장 담당자 (`SITE_MANAGER`) | 한 Manager는 하나의 현장에만 소속되며, 한 현장에는 여러 Manager가 배정될 수 있다. 자기 현장의 공정·계획·요청·현장 간 이관을 관리한다. | 자기 현장과 중앙 창고 범위의 재고·장비·공정·계획을 조회하고, 자기 현장을 요청/출발/도착지로 하는 처리를 수행한다. |
| 작업자 (`WORKER`) | `workers` 프로필과 로그인 계정이 1:1로 연결되며 한 현장에 소속된다. | 자기 현장 재고와 가용 여부, 활성 배정 공정, 본인 요청을 조회하고 자재 사용·자재 요청·장비 요청·같은 현장 소형 장비 대여·반납을 수행한다. |

- `users`의 부분 UNIQUE 인덱스 `uq_single_admin`은 `ADMIN` 계정 한 명을 보장한다.
- `site_manager_assignments.user_id`의 `UNIQUE` 제약은 Manager의 단일 현장 소속을 보장한다.
- `workers.user_id`의 `UNIQUE` 제약은 Worker 사용자 계정과 작업자 프로필의 1:1 연결을 보장한다.

## 3. 시나리오

### SC-01. 공정 진척 및 자원 계획 관리

- **사용자**: SITE_MANAGER, ADMIN
- **상황**: A 현장 Manager가 담당 공정의 진척을 갱신하고, 공정에 필요한 자재·장비·인력 계획을 등록해야 한다.
- **목표 또는 기대 동작**: Manager는 자기 현장 공정만 갱신하고 계획을 저장한다. ADMIN은 모든 현장을 조회하고 자원 계획을 저장할 수 있다.

**진행 흐름**

1. Manager가 자기 현장의 `work_stages`를 조회하고 공정 상태와 진척률을 입력한다.
2. 시스템은 공정 행을 잠그고 Manager의 현장 소속을 검증한다. 진척률은 0~100이어야 하며, 완료 상태는 100%여야 한다.
3. 완료로 변경할 때 해당 공정에 미반납 `tool_rentals`가 있으면 `409 Conflict`로 거부한다.
4. Manager 또는 ADMIN은 `stage_material_plans`, `stage_equipment_plans`, `stage_worker_plans`에 공정별 자재·장비·직종 계획을 저장한다.

**실행 예시**

```bash
curl -X PATCH http://127.0.0.1:60125/api/stages/3/progress \
  -H 'Content-Type: application/json' \
  -d '{"status":"IN_PROGRESS","progress_percent":72.5}'
```

**결과**: 권한이 있는 Manager의 공정 행만 갱신된다. 공정별 계획은 각 계획 테이블에 공정과 자원 조합별로 저장되며, 미반납 소형 장비가 있는 공정은 완료 처리되지 않는다.

### SC-02. Worker 자재명→코드 요청과 다중 출발지 분할 조달

- **사용자**: WORKER, SITE_MANAGER, 출발 현장 SITE_MANAGER
- **상황**: A 현장 Worker가 배정된 공정에 필요한 스테인리스 배관을 요청하고, A 현장 Manager가 중앙 창고와 B 현장 창고로 나누어 조달한다.
- **목표 또는 기대 동작**: Worker는 자재명 검색 결과에서 자재 코드 `MAT-PIPE`를 선택해 수량과 사유를 요청한다. Manager는 출발지별 배정 합계를 요청 수량과 같게 저장하며, 중앙분은 즉시 불출하고 타 현장분은 출발·도착 Manager 확인 뒤 완료한다.

**진행 흐름**

1. Worker가 `/api/materials/search-by-name?name=스테인리스%20배관`으로 자재명에서 코드와 단위를 조회한 뒤 `MAT-PIPE`, 수량, 사유를 제출한다.
2. 시스템은 Worker의 활성 `worker_assignments` 공정 또는 자기 현장의 진행 중 `work_stages`를 연결하고 `material_requests` 및 `material_request_actions`를 생성한다.
3. A Manager가 조달 가능 수량을 조회한다. 타 현장 후보는 현장 보유량에서 미완료 공정의 잔여 계획량과 대기 배정 예약량을 뺀 값이다.
4. A Manager가 중앙 창고와 B 현장 창고의 배정 수량을 저장한다. 중앙분은 `inventory_balances`를 잠근 뒤 즉시 `DISPATCH` 거래와 완료 배정을 기록하고, B 현장분은 `material_request_allocations`의 `PENDING_SOURCE_MANAGER`로 기록한다.
5. B Manager가 불출을 승인하면 배정은 `PENDING_DESTINATION_MANAGER`가 된다. A Manager가 수령 확인할 때 출발 현장의 잔여 계획량과 다른 대기 배정량을 다시 계산한 뒤, 통과한 경우에만 `TRANSFER` 거래와 재고 이동을 기록한다.

**실행 예시**

```bash
curl -X POST http://127.0.0.1:60125/api/material-requests \
  -H 'Content-Type: application/json' \
  -d '{"material_code":"MAT-PIPE","quantity":100,"notes":"배관 설치 공정 필요"}'

curl -X POST http://127.0.0.1:60125/api/material-requests/12/allocations \
  -H 'Content-Type: application/json' \
  -d '{"allocations":[{"source_location_id":1,"quantity":31},{"source_location_id":3,"quantity":69}]}'
```

**결과**: `material_requests`는 중앙분만 완료되면 `PARTIALLY_FULFILLED`이고, B 현장분까지 완료되면 `COMPLETED`가 된다. 각 출발지 배정은 `material_request_allocations`에 남고, 실제 재고 이동마다 `material_transactions`에 `DISPATCH` 또는 `TRANSFER` 이력이 남는다.

### SC-03. Manager 중앙 재고 부족 입고 요청과 ADMIN 자동 불출

- **사용자**: SITE_MANAGER, ADMIN
- **상황**: A 현장 Manager가 공정용 자재를 중앙 창고에 직접 요청했으나 중앙 재고가 부족하다.
- **목표 또는 기대 동작**: 시스템은 부족 요청을 `central_procurement_requests`의 `PENDING_ADMIN`으로 만들고, ADMIN이 요청량 이상을 입고하면 중앙 입고와 요청 현장 자동 불출을 함께 완료한다.

**진행 흐름**

1. A Manager가 공정, 자재, 수량, 메모를 제출한다. 시스템은 중앙 `inventory_balances` 행을 잠가 현재 재고를 확인한다.
2. 재고가 충분하면 중앙 재고 차감, A 현장 재고 증가, `DISPATCH` 거래를 즉시 처리한다. 부족하면 `central_procurement_requests` 행과 관련 알림을 생성한다.
3. ADMIN이 `PENDING_ADMIN` 요청의 `received_qty`를 제출한다. 시스템은 요청 행을 `FOR UPDATE`로 잠그고 `received_qty >= requested_qty`를 확인한다.
4. 같은 트랜잭션에서 중앙 재고 입고와 `RECEIPT` 거래, 요청 수량의 중앙 차감과 현장 재고 증가, `DISPATCH` 거래를 처리한다.
5. 시스템은 요청을 `COMPLETED`로 갱신하면서 `fulfilled_by`, `receipt_tx_id`, `dispatch_tx_id`, `completed_at`을 함께 저장하고 요청자와 해당 현장 Manager에게 완료 알림을 생성한다.

**실행 예시**

```bash
curl -X POST http://127.0.0.1:60125/api/procurement-requests/5/fulfill \
  -H 'Content-Type: application/json' \
  -d '{"received_qty":1000,"notes":"납품 확인"}'
```

**결과**: `central_procurement_requests`의 완료 행은 정확히 생성한 `material_transactions`의 `RECEIPT` 및 `DISPATCH` 거래 ID를 FK로 보관한다. 입고량이 요청량보다 크면 초과분은 중앙 창고에 남고 요청 수량만 현장으로 불출된다.

### SC-04. 소형 장비 대여와 현장 간 장비 조달

- **사용자**: WORKER, 요청·출발 현장 SITE_MANAGER, ADMIN
- **상황**: Worker는 자기 현장 장비를 즉시 대여하거나, 없는 소형 장비를 요청한다. Manager는 다른 현장 장비를 현장 간 이관할 수도 있다.
- **목표 또는 기대 동작**: 같은 현장 가용 소형 장비만 즉시 대여한다. Worker 외부 장비 요청은 Manager가 실제 자산과 출발지를 선택하며, 중앙 출발은 ADMIN 승인, 타 현장 출발은 출발 Manager 불출 승인으로 즉시 이동 완료된다. Manager 간 장비 이관은 출발 Manager 불출과 도착 Manager 수령으로 완료된다.

**진행 흐름**

1. Worker가 자기 현장의 `AVAILABLE` `SMALL_TOOL`을 선택해 `tool_rentals`를 생성한다. 시스템은 장비 행과 열린 대여를 잠그고 장비를 `RENTED`로 변경한다. 반납 시 `returned_at`을 기록하고 장비를 `AVAILABLE`로 돌린다.
2. 자기 현장에 없는 장비가 필요하면 Worker가 등록된 소형 장비명과 사유를 제출한다. Manager는 같은 장비명의 가용 `equipment` 자산을 선택한다.
3. 선택 장비가 중앙 창고에 있으면 요청은 `PENDING_ADMIN`이고 ADMIN 승인으로, 다른 현장에 있으면 `PENDING_SOURCE_MANAGER`이고 출발 Manager 승인으로 처리한다. 두 경우 모두 장비는 트랜잭션 안에서 목적 현장으로 이동해 `AVAILABLE`, 요청은 `COMPLETED`가 된다. 별도의 도착 수령 단계는 없다.
4. Manager 간 직접 이관은 다른 현장의 가용 `SMALL_TOOL`만 대상으로 `equipment_transfer_requests`를 만든다. 출발 Manager 확인은 장비를 `IN_TRANSIT`와 `PENDING_DESTINATION_RECEIPT`로 바꾸고, 도착 Manager 수령이 위치를 갱신해 `AVAILABLE`과 `COMPLETED`로 끝낸다.
5. Manager 간 직접 이관에는 ADMIN 승인 단계가 없다. 예를 들어 `/api/equipment-transfers/8/approve`는 변경 없이 `409 Conflict`를 반환한다.

**실행 예시**

```bash
curl -X POST http://127.0.0.1:60125/api/worker-tool-requests \
  -H 'Content-Type: application/json' \
  -d '{"requested_equipment_name":"함마드릴","reason":"벽체 천공 작업 필요"}'

curl -X POST http://127.0.0.1:60125/api/equipment-transfers/8/confirm-source
curl -X POST http://127.0.0.1:60125/api/equipment-transfers/8/receive
```

**결과**: `tool_rentals`의 열린 대여는 장비당 하나만 존재한다. Worker 외부 장비 요청은 `worker_equipment_requests`에, Manager 간 직접 이관은 `equipment_transfer_requests`에 분리되어 기록된다. 두 흐름 모두 가용 장비·출발 위치·역할을 재검증한다.

### SC-05. 중장비 예약 처리

- **사용자**: SITE_MANAGER, ADMIN
- **상황**: A 현장 Manager가 자기 공정에 중앙 창고의 고소작업대를 기간 지정으로 투입하려고 한다.
- **목표 또는 기대 동작**: Manager는 자기 현장 공정에 대해서만 중앙의 가용 중장비를 예약하고, ADMIN은 승인 또는 사유를 포함한 반려를 처리한다. 같은 장비의 겹치는 예약 기간은 허용되지 않는다.

**진행 흐름**

1. A Manager가 중앙에 있고 `AVAILABLE`인 `HEAVY` 장비, 자기 현장 공정, 시작일과 종료일을 제출한다.
2. 시스템은 공정과 장비 행을 잠그고 권한·분류·중앙 위치·가용 상태를 검증한 뒤 `heavy_equipment_reservations`에 `REQUESTED` 예약을 생성하고 ADMIN에게 알린다.
3. ADMIN은 예약 행을 잠근 뒤 `APPROVED`로 승인하거나 반려 사유와 함께 `REJECTED`로 처리한다.
4. 승인된 예약은 요청 현장 Manager가 시작 처리하면 장비 위치가 현장 창고로 바뀌고 상태가 `IN_USE`가 된다. 반납 처리하면 중앙 창고로 돌아가며 예약은 `RETURNED`가 된다.
5. 스키마의 `excl_heavy_eq_period` GiST 배제 제약은 취소·반려가 아닌 같은 장비의 기간 겹침을 거부한다.

**실행 예시**

```bash
curl -X POST http://127.0.0.1:60125/api/heavy-reservations \
  -H 'Content-Type: application/json' \
  -d '{"equipment_id":1,"stage_id":3,"start_date":"2027-02-01","end_date":"2027-02-03","notes":"고소 작업"}'
```

**결과**: 예약은 `REQUESTED`로 생성되고, 승인·반려·투입·반납 상태가 `heavy_equipment_reservations`에 남는다. 중복 기간은 데이터베이스 제약 위반으로 API에서 `409 Conflict`로 변환된다.

### SC-06. [예외 상황] 동시 불출·분할 조달 예약·최종 재검증 실패

- **사용자**: ADMIN, 요청·출발 현장 SITE_MANAGER
- **상황**: 두 ADMIN 처리 단위가 같은 중앙 재고를 동시에 불출하려 하거나, B 현장 자재를 분할 조달로 예약한 뒤 B 현장의 잔여 계획량 또는 다른 대기 배정량이 변한다.
- **목표 또는 기대 동작**: 중앙 불출은 한 트랜잭션만 성공한다. 분할 조달의 도착 수령은 출발 현장의 최신 재고·미완료 공정 잔여량·다른 예약량을 다시 검증하고 부족하면 `409 Conflict`와 롤백으로 끝난다.

**진행 흐름**

1. 중앙 불출은 중앙 `inventory_balances` 행을 `FOR UPDATE`로 잠근다. 먼저 잠금을 얻은 처리만 수량을 차감하고 거래를 만든다.
2. 후속 처리는 커밋된 최신 수량을 확인하고 부족하면 `ConflictError`를 발생시킨다. Flask API는 이를 HTTP 409으로 변환하고 트랜잭션을 롤백한다.
3. 분할 조달 저장 시 타 현장 배정은 `material_request_allocations`에 `PENDING_SOURCE_MANAGER`로 기록되어 후보 조회의 예약량으로 차감된다.
4. 도착 Manager 수령 시 시스템은 배정 행, 출발 현장의 미완료 `work_stages`, 출발 `inventory_balances`를 잠근 뒤, 다른 대기 배정량을 포함한 가용 수량을 재계산한다.
5. 가용 수량이 배정량보다 작으면 409을 반환하며 출발·도착 재고, `material_transactions`, 배정 상태, 원 요청 상태를 변경하지 않는다.

**실행 예시**

```bash
# 아래 테스트 코드는 동시 중앙 불출과 일반 현장 간 이관의 최종 재검증을 포함한다.
# 이 문서 작업에서는 DB 초기화 위험 때문에 실행하지 않았다.
.venv/bin/pytest -q tests/test_integration.py -k 'concurrent_admin_dispatch or transfer_final_confirmation'
```

**결과**: `tests/test_integration.py`에는 `test_concurrent_admin_dispatch_allows_one_transaction_only`와 `test_transfer_final_confirmation_revalidates_source_remaining_plan`이 있다. 분할 조달의 예약량 포함 최종 검증은 `receive_material_allocation` 구현에 있으나, 이 문서 작성 시 그 경쟁 실패를 직접 검증하는 별도 자동 테스트 결과는 기록하지 않는다.

### SC-07. [예외 상황] 입고량 부족 중앙 입고 요청 처리

- **사용자**: ADMIN
- **상황**: ADMIN이 `PENDING_ADMIN` 중앙 입고 요청을 처리하면서 `received_qty`에 요청량보다 작은 값을 입력한다.
- **목표 또는 기대 동작**: 시스템은 자동 불출 조건을 만족하지 못한 입력을 HTTP 400으로 거부하고, 입고 거래·불출 거래·재고·요청 상태와 두 거래 FK를 바꾸지 않는다.

**진행 흐름**

1. ADMIN이 예를 들어 `/api/procurement-requests/5/fulfill`에 `received_qty`를 제출한다.
2. 시스템은 요청 행을 잠근 뒤 요청 상태가 `PENDING_ADMIN`인지 확인한다.
3. `received_qty < requested_qty`이면 `ValidationError`를 발생시킨다.
4. API 래퍼는 `ValidationError`를 HTTP 400으로 변환한다. 재고 업서트, `RECEIPT`·`DISPATCH` 거래 생성, 요청 완료 갱신보다 앞에서 검증하므로 변경할 데이터가 없다.

**실행 예시**

```bash
curl -X POST http://127.0.0.1:60125/api/procurement-requests/5/fulfill \
  -H 'Content-Type: application/json' \
  -d '{"received_qty":99,"notes":"부분 납품"}'
```

**결과**: 요청량이 100인 경우 응답은 HTTP 400이다. `central_procurement_requests`는 `PENDING_ADMIN`을 유지하고 `receipt_tx_id`와 `dispatch_tx_id`는 설정되지 않으며, `inventory_balances`와 `material_transactions`는 변하지 않는다. 이 경계값에 대한 별도 자동 테스트는 현재 `tests/test_integration.py`에 없다.

### SC-08. [예외 상황] 권한 없는 Manager의 불출 또는 수령

- **사용자**: 권한 없는 SITE_MANAGER, 출발·도착 현장 SITE_MANAGER
- **상황**: A 현장 Manager가 B 현장 출발 장비/자재의 불출을 처리하거나, B 현장 Manager가 A 현장 도착 수령을 처리하려 한다.
- **목표 또는 기대 동작**: 시스템은 각 요청의 출발지 또는 요청 현장과 Manager 소속 현장이 일치하는지 먼저 확인하고, 일치하지 않으면 HTTP 403으로 거부한다.

**진행 흐름**

1. 장비 이관, Worker 외부 장비 요청, Manager 자재 이관, 분할 조달 배정의 불출 처리에서 시스템은 출발 현장 `site_id`를 확인한다.
2. 수령 처리에서는 요청 현장 `site_id`를 확인한다.
3. `assert_manage`가 권한 없는 Manager를 발견하면 `ForbiddenError`를 발생시킨다.
4. API 래퍼는 `ForbiddenError`를 HTTP 403으로 변환한다. 권한 검사는 재고·장비·상태 갱신 전에 수행된다.

**실행 예시**

```bash
# A 현장 Manager 세션으로 B 현장 출발 이관을 확인하려는 요청
curl -X POST http://127.0.0.1:60125/api/equipment-transfers/8/confirm-source
```

**결과**: A Manager가 해당 이관의 출발 현장 Manager가 아니면 HTTP 403을 받으며, 장비 위치·상태와 요청 상태는 유지된다. 현재 통합 테스트에는 Worker의 중앙 자재 승인 403 검증은 있으나, 이 Manager 출발/도착 권한 조합의 별도 자동 테스트 결과는 없다.

## 4. 시스템 구조

### 4.1 구성 요소

```
[사용자 브라우저 (HTML/CSS/JavaScript)]
             │ HTTP / JSON / 세션 쿠키
             ▼
[Flask 응용 프로그램 (Python 3 / psycopg 3)]
             │ 매개변수 바인딩(%s), 역할 검증, 트랜잭션, 행 잠금
             ▼
[PostgreSQL 16]
             └─ btree_gist 확장
```

| 구성 요소 | 역할 | 사용 기술 |
|---|---|---|
| 프론트엔드 | 역할별 화면, 공정·재고·장비·요청·알림 조회와 입력 | HTML5, CSS3, JavaScript |
| 백엔드 | REST API, 세션 인증, 역할 검증, 상태 전이와 알림 처리 | Python 3, Flask, psycopg 3 |
| 데이터베이스 | 3NF 데이터 저장, 제약조건, 재고·장비·배정 동시성 제어 | PostgreSQL 16, `btree_gist` |

### 4.2 테이블 구성

| 테이블 | 설명 | 기본키 | 주요 관계·제약 |
|---|---|---|---|
| `users` | 로그인 계정과 역할 | `user_id` | `username` UNIQUE, 역할 CHECK, `uq_single_admin` |
| `sites` | 건설 현장 | `site_id` | `site_code` UNIQUE, 공사 기간 CHECK |
| `site_manager_assignments` | Manager 현장 소속 | `assignment_id` | `site_id`, `user_id` FK; `user_id` UNIQUE |
| `workers` | Worker 프로필·현장·직종 | `worker_id` | `user_id`, `site_id` FK; `user_id`, `worker_code` UNIQUE |
| `work_stages` | 현장별 공정·기간·진척률 | `stage_id` | `site_id` FK; `UNIQUE(site_id, stage_name)`, 상태·날짜·진척률 CHECK |
| `drawings` | 공정 도면 메타데이터 | `drawing_id` | `stage_id`, `uploaded_by` FK; `UNIQUE(stage_id, drawing_no)` |
| `materials` | 자재 마스터 | `material_id` | `material_code` UNIQUE, 단위 NOT NULL |
| `inventory_locations` | 중앙·현장 창고 | `location_id` | 현장은 `site_id` FK 및 UNIQUE, 중앙은 `uq_one_central_location` |
| `inventory_balances` | 위치별 자재 현재고 | `balance_id` | 위치·자재 FK; `UNIQUE(location_id, material_id)`, `quantity >= 0` |
| `material_transactions` | 입고·불출·사용·이관 거래 | `tx_id` | 위치·공정·자재·요청자·승인자 FK; 유형·상태·수량 CHECK |
| `stage_material_plans` | 공정별 자재 계획 | `plan_id` | 공정·자재 FK; `UNIQUE(stage_id, material_id)` |
| `material_requests` | Worker 자재 요청 | `request_id` | 요청자·현장·공정·자재·선택 출발지 FK; 요청 유형·상태·수량 CHECK |
| `material_request_allocations` | Worker 요청의 출발지별 분할 조달 | `allocation_id` | 요청·출발지·처리자 FK; `UNIQUE(request_id, source_location_id)` |
| `material_request_actions` | Worker 자재 요청 행위 이력 | `action_id` | 요청·행위자 FK; 행위 유형 CHECK |
| `central_procurement_requests` | 중앙 부족분 입고 요청 | `procurement_request_id` | 요청자·현장·공정·자재·처리자 FK, `receipt_tx_id`·`dispatch_tx_id`는 `material_transactions` FK |
| `manager_material_transfer_requests` | Manager 직접 현장 간 자재 이관 | `manager_transfer_request_id` | 요청자·현장·출발/도착 창고·자재·처리자 FK; 출발≠도착 CHECK |
| `notifications` | 수신자별 알림 | `notification_id` | 수신자·행위자·선택적 `material_requests` FK |
| `equipment` | 장비 자산·분류·현재 위치·상태 | `equipment_id` | 현재 위치 FK; `asset_code` UNIQUE, 분류·상태 CHECK |
| `equipment_transfer_requests` | Manager 간 소형 장비 이관 | `transfer_request_id` | 장비·요청 현장·출발/도착 창고·요청자·확인자 FK; 출발≠도착 CHECK |
| `stage_equipment_plans` | 공정별 장비 계획 | `plan_id` | 공정 FK; `UNIQUE(stage_id, equipment_type, category)` |
| `tool_rentals` | 소형 장비 대여·반납 | `rental_id` | 장비·공정·대여자 FK; `uq_tool_open_rental`로 미반납 장비 1건 |
| `heavy_equipment_reservations` | 중장비 기간 예약 | `reservation_id` | 장비·공정·요청/승인자 FK; `excl_heavy_eq_period` 기간 배제 제약 |
| `worker_equipment_requests` | Worker 외부 소형 장비 요청 | `tool_request_id` | Worker·공정·선택 장비·출발/도착 창고·처리자 FK; 장비명·사유·상태 CHECK |
| `stage_worker_plans` | 공정별 직종 인력 계획 | `plan_id` | 공정 FK; `UNIQUE(stage_id, trade)` |
| `worker_assignments` | Worker 공정 기간 배정 | `assignment_id` | Worker·공정·배정자 FK; `excl_worker_period` 기간 배제 제약 |

- 정규화 수준은 제3정규형(3NF)이다. 사용자·현장 소속·공정·자재 마스터·창고·현재고·거래·요청·알림을 별도 관계로 분리하고 FK로 연결한다.
- `inventory_balances`는 거래 이력 집계를 매번 수행하지 않기 위한 현재고 관계이다. 재고를 변경하는 서비스는 해당 `material_transactions` 기록을 같은 트랜잭션에서 작성한다.

### 4.3 트랜잭션·동시성 처리

| 작업 | 실제 잠금·검증 | 원자적 결과 |
|---|---|---|
| 중앙 초기 불출 | 중앙 `inventory_balances` 행 `FOR UPDATE`, 수량 검증 | 중앙 차감·현장 증가·`DISPATCH` 거래를 함께 처리한다. 동시 처리 중 부족하면 409과 롤백이다. |
| Worker 분할 조달 저장 | `material_requests`와 각 출발지 재고 행 `FOR UPDATE`, 배정 합계·출발지·가용 수량 검증 | 중앙분 재고 이동·`DISPATCH`·완료 배정과 타 현장 대기 배정을 한 요청 처리 단위로 저장한다. |
| 타 현장 분할 조달 수령 | 배정 행, 출발 현장 미완료 `work_stages`, 출발 재고 행 `FOR UPDATE`; 잔여 계획·다른 대기 배정 재계산 | 통과하면 출발 차감·도착 증가·`TRANSFER`·배정/요청 상태를 갱신한다. 부족하면 409과 롤백이다. |
| Manager 직접 자재 이관 수령 | 이관 요청, 출발 현장 미완료 공정, 출발 재고 행 잠금 | 잔여 계획을 재검증한 뒤 재고 이동·`TRANSFER`·완료 상태를 함께 기록한다. |
| 중앙 부족분 입고 처리 | `central_procurement_requests` 행 `FOR UPDATE`, ADMIN·`PENDING_ADMIN`·`received_qty >= requested_qty` 검증; 중앙 차감은 `quantity >=` 조건 UPDATE | `RECEIPT`, 중앙 입고, 현장 자동 `DISPATCH`, 요청 완료와 두 거래 FK, 알림을 하나의 트랜잭션으로 처리한다. |
| Manager 간 장비 이관 | 요청 생성 시 장비 행, 출발 확인 시 요청·장비 행, 도착 수령 시 요청 행을 잠그고 장비 상태를 조건부 갱신 | 출발 확인은 `IN_TRANSIT`, 도착 수령은 위치 변경·`AVAILABLE`·`COMPLETED`와 완료 알림을 함께 처리한다. |
| Worker 외부 장비 요청 | 요청 행과 선택 장비 행을 잠그고 장비명·출발 위치·가용 상태·대기 요청을 검증 | 중앙 ADMIN 또는 출발 Manager 승인에서 장비 위치·`AVAILABLE`과 요청 `COMPLETED`를 함께 갱신한다. |
| 중장비·작업자 기간 | `heavy_equipment_reservations` 또는 `worker_assignments`의 GiST 배제 제약 | 취소·반려 외 중장비 예약, 취소 외 Worker 배정의 기간 중복을 데이터베이스가 거부한다. |

- 애플리케이션은 `with connect()` 블록에서 요청을 처리한다. 예외가 발생하면 psycopg 트랜잭션이 커밋되지 않으며, API는 `ConflictError`를 409, `ValidationError`를 400, `ForbiddenError`를 403으로 변환한다.
- 코드에서 별도의 격리 수준을 지정하지 않았으므로 PostgreSQL 기본 `READ COMMITTED`를 사용한다.

### 4.4 인덱스

| 인덱스·제약 | 테이블(컬럼) | 용도 |
|---|---|---|
| `uq_single_admin` | `users(role) WHERE role='ADMIN'` | ADMIN 계정 하나 보장 |
| `uq_one_central_location` | `inventory_locations(location_type) WHERE location_type='CENTRAL'` | 중앙 창고 하나 보장 |
| `UNIQUE(location_id, material_id)` | `inventory_balances` | 위치·자재 현재고 단일 행 및 UPSERT 보장 |
| `idx_material_allocation_source_pending` | `material_request_allocations(source_location_id, status)` | 출발지 대기 배정 조회 |
| `idx_procurement_pending` | `central_procurement_requests(status, created_at DESC)` | 대기 입고 요청 조회 |
| `idx_manager_material_transfer_status` | `manager_material_transfer_requests(status, created_at DESC)` | Manager 자재 이관 상태 조회 |
| `uq_tool_open_rental` | `tool_rentals(equipment_id) WHERE returned_at IS NULL` | 장비 이중 대여 방지 |
| `excl_heavy_eq_period` | `heavy_equipment_reservations(equipment_id, daterange(...))` | 중장비 예약 기간 중복 방지 |
| `excl_worker_period` | `worker_assignments(worker_id, daterange(...))` | Worker 배정 기간 중복 방지 |
| `idx_mat_tx_search` | `material_transactions(created_at DESC, from_location_id, to_location_id, stage_id)` | 거래 이력 검색 |
| `idx_work_stages_site_status` | `work_stages(site_id, status, planned_end_date)` | 현장·상태별 공정 조회 |
| `idx_tool_rentals_stage_open` | `tool_rentals(stage_id, rented_at) WHERE returned_at IS NULL` | 공정의 미반납 장비 조회 |

### 4.5 실행 환경과 초기화 절차

- 실행 환경: PostgreSQL 16, Python 3, Flask, psycopg 3
- 의존성 설치: `.venv/bin/pip install -r requirements.txt`
- 환경 변수 로드: `set -a; source .env; set +a`
- 스키마 생성: `psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f schema.sql`
- 초기 데이터 입력: `psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f seed.sql`
- 프로그램 실행: `.venv/bin/python app.py`
- 통합 테스트: `.venv/bin/pytest -q tests/test_integration.py`

> **주의:** `schema.sql`은 `DROP TABLE IF EXISTS ... CASCADE`로 프로젝트 테이블을 삭제한 뒤 재생성한다. `tests/test_integration.py`의 세션 fixture도 테스트 시작 시 `schema.sql`과 `seed.sql`을 다시 적용한다. 두 명령 모두 대상 `DATABASE_URL`의 데이터를 삭제·재생성하므로 운영 DB나 보존할 데이터가 있는 DB에서는 실행하지 말고, 별도 개발 DB와 백업을 사용한다.

## 5. 역할 분담

| 팀원 | 담당 |
|---|---|
| 김준성 (2021112070) | 1인 팀 단독 수행. 요구사항·사용자 시나리오·ERD·3NF 스키마 설계, Flask/psycopg 백엔드, 역할별 웹 UI, 데이터 무결성·동시성·권한 테스트를 담당한다. |

## 6. 기타 메모

- 시나리오 참조는 XLSX Requirement 시트에서 SC-01~SC-08 기준으로 맞췄다. 장비 이관 및 중앙 입고 관련 기존 참조는 각각 SC-04 및 SC-03/SC-07로 연결한다.
- 자동 테스트는 `tests/test_integration.py`의 코드 존재와 검증 대상을 근거로 서술했다. 이 문서 정리 작업에서는 데이터 초기화 위험 때문에 pytest를 실행하지 않았으며, 실행 결과를 기재하지 않았다.
- Worker 외부 장비 요청의 이동 완료 정책과 Manager 간 장비 이관의 도착 수령 정책은 서로 다르다. 전자는 승인 시 즉시 완료되고, 후자는 `PENDING_DESTINATION_RECEIPT` 수령 확인을 거친다.

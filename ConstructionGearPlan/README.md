# Construction GearPlan

다중 건설 현장의 공정, 자재, 장비, 인력 및 역할별 요청·승인을 관리하는 Flask/PostgreSQL 16 웹 애플리케이션입니다.

## 실행 환경

- PostgreSQL 16 + `btree_gist`
- Python 3.12
- Flask 3, psycopg 3
- 기본 웹 주소: `http://127.0.0.1:60125`

## 설치 및 실행

> `sql/schema.sql`은 Construction GearPlan 테이블을 삭제한 뒤 재생성합니다. 보존할 DB에서는 실행하지 마세요.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
# .env의 DATABASE_URL, SECRET_KEY, PORT를 환경에 맞게 설정
set -a; source .env; set +a
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f sql/schema.sql
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f sql/seed.sql
.venv/bin/python src/app.py
```

## 데모 계정

모든 계정의 비밀번호는 `demo1234`입니다.

- ADMIN: `admin`
- A 현장 Manager: `manager_a1`, `manager_a2`
- B 현장 Manager: `manager_b1`
- A 현장 Worker: `worker_a1`, `worker_a2`
- B 현장 Worker: `worker_b1`, `worker_b2`

## 테스트

```bash
.venv/bin/pytest -q src/tests/test_integration.py
```

통합 테스트는 개발 DB에 `sql/schema.sql`과 `sql/seed.sql`을 다시 적용합니다.

## 제출 문서

- `docs/ConstructionGearPlan_user-scenario.md`
- `docs/ConstructionGearPlan_spec.xlsx`
- `docs/ConstructionGearPlan_erd.md` 및 HTML ERD 산출물
- `docs/ConstructionGearPlan_erd.pdf` (5장 ERD 다이어그램)
- `docs/ConstructionGearPlan_report.tex`
- `docs/ConstructionGearPlan_report.pdf`

## 시연 상황별 실행 방법

- 정상 흐름: Worker로 자재를 요청하고 Manager의 `요청 승인`에서 조달 계획을 저장합니다.
- 동시 트랜잭션: `.venv/bin/pytest -q src/tests/test_integration.py -k concurrent_admin_dispatch`를 실행합니다.
- 잘못된 입력: 중앙 부족분 입고 요청에서 요청 수량보다 작은 입고 수량을 입력하면 HTTP 400을 반환합니다.
- 롤백·무결성: `.venv/bin/pytest -q src/tests/test_integration.py -k transfer_final_confirmation`로 최종 이관 재검증을 확인합니다.

## 저장소

[GitHub 저장소](https://github.com/zwera/ConstructionGearPlan)

## 시연 동영상

[Google Drive 시연 동영상](https://drive.google.com/drive/folders/1cdBF4Ts6ag-dMj0cUgOLPmolCPoa-9_Y?usp=drive_link)

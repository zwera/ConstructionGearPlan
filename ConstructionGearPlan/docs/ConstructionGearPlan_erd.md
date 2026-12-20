# Construction GearPlan — schema.sql 기준 ERD

## 기준과 표기

이 산출물은 `schema.sql`의 PostgreSQL DDL을 그대로 전사한 25개 테이블의 ERD 카탈로그다. 다이어그램의 관계 라벨은 **자식 테이블의 FK 컬럼명**이다. 동일한 대상 테이블을 향하는 여러 FK도 합치지 않고 각각 그렸다. 컬럼 표의 `실제 DDL 정의`는 타입, IDENTITY, PK/FK, `NOT NULL`, `DEFAULT`, `UNIQUE`, `CHECK`, `ON DELETE`를 포함한 컬럼 정의 원문이다.

## 관계도

### 현장·공정·도면

```mermaid
erDiagram
  sites o|--o| inventory_locations : site_id
  sites ||--o{ site_manager_assignments : site_id
  users ||--o| site_manager_assignments : user_id
  sites ||--o{ work_stages : site_id
  work_stages ||--o{ drawings : stage_id
  users ||--o{ drawings : uploaded_by
```

### 재고·자재 거래

```mermaid
erDiagram
  inventory_locations ||--o{ inventory_balances : location_id
  materials ||--o{ inventory_balances : material_id
  work_stages ||--o{ stage_material_plans : stage_id
  materials ||--o{ stage_material_plans : material_id
  inventory_locations o|--o{ material_transactions : from_location_id
  inventory_locations o|--o{ material_transactions : to_location_id
  work_stages o|--o{ material_transactions : stage_id
  materials ||--o{ material_transactions : material_id
  users ||--o{ material_transactions : requested_by
  users o|--o{ material_transactions : approved_by
```

### 자재 요청 흐름·알림

```mermaid
erDiagram
  users ||--o{ material_requests : requester_user_id
  sites ||--o{ material_requests : requester_site_id
  work_stages ||--o{ material_requests : stage_id
  materials ||--o{ material_requests : material_id
  inventory_locations o|--o{ material_requests : source_location_id
  material_requests ||--o{ material_request_allocations : request_id
  inventory_locations ||--o{ material_request_allocations : source_location_id
  users o|--o{ material_request_allocations : source_approved_by
  users o|--o{ material_request_allocations : received_by
  material_requests ||--o{ material_request_actions : request_id
  users ||--o{ material_request_actions : actor_user_id
  users ||--o{ central_procurement_requests : requester_user_id
  sites ||--o{ central_procurement_requests : requester_site_id
  work_stages ||--o{ central_procurement_requests : stage_id
  materials ||--o{ central_procurement_requests : material_id
  users o|--o{ central_procurement_requests : fulfilled_by
  material_transactions o|--o{ central_procurement_requests : receipt_tx_id
  material_transactions o|--o{ central_procurement_requests : dispatch_tx_id
  users ||--o{ manager_material_transfer_requests : requester_user_id
  sites ||--o{ manager_material_transfer_requests : requester_site_id
  inventory_locations ||--o{ manager_material_transfer_requests : source_location_id
  inventory_locations ||--o{ manager_material_transfer_requests : destination_location_id
  materials ||--o{ manager_material_transfer_requests : material_id
  users o|--o{ manager_material_transfer_requests : source_approved_by
  users o|--o{ manager_material_transfer_requests : received_by
  users ||--o{ notifications : recipient_user_id
  users o|--o{ notifications : actor_user_id
  material_requests o|--o{ notifications : request_id
```

### 장비 계획·대여·이관

```mermaid
erDiagram
  inventory_locations ||--o{ equipment : current_location_id
  equipment ||--o{ equipment_transfer_requests : equipment_id
  sites ||--o{ equipment_transfer_requests : requester_site_id
  inventory_locations ||--o{ equipment_transfer_requests : source_location_id
  inventory_locations ||--o{ equipment_transfer_requests : destination_location_id
  users ||--o{ equipment_transfer_requests : requested_by
  users o|--o{ equipment_transfer_requests : source_confirmed_by
  work_stages ||--o{ stage_equipment_plans : stage_id
  equipment ||--o{ heavy_equipment_reservations : equipment_id
  work_stages ||--o{ heavy_equipment_reservations : stage_id
  users ||--o{ heavy_equipment_reservations : requested_by
  users o|--o{ heavy_equipment_reservations : approved_by
  equipment ||--o{ tool_rentals : equipment_id
  work_stages ||--o{ tool_rentals : stage_id
  users ||--o{ tool_rentals : rented_by
```

### 인력·작업자 장비 요청

```mermaid
erDiagram
  users ||--o| workers : user_id
  sites ||--o{ workers : site_id
  users ||--o{ worker_equipment_requests : worker_user_id
  work_stages ||--o{ worker_equipment_requests : stage_id
  equipment o|--o{ worker_equipment_requests : selected_equipment_id
  inventory_locations o|--o{ worker_equipment_requests : selected_source_location_id
  inventory_locations ||--o{ worker_equipment_requests : destination_location_id
  users o|--o{ worker_equipment_requests : manager_approved_by
  users o|--o{ worker_equipment_requests : source_confirmed_by
  users o|--o{ worker_equipment_requests : admin_approved_by
  work_stages ||--o{ stage_worker_plans : stage_id
  workers ||--o{ worker_assignments : worker_id
  work_stages ||--o{ worker_assignments : stage_id
  users ||--o{ worker_assignments : assigned_by
```

## DB 제약과 애플리케이션 규칙의 구분

- `central_procurement_requests.receipt_tx_id` 및 `dispatch_tx_id`는 각각 `material_transactions(tx_id)`를 참조하는 **nullable FK**일 뿐이다. DDL에는 전자가 `RECEIPT`, 후자가 `DISPATCH`인지, 두 거래의 자재·수량·위치가 요청과 일치하는지, 완료 시 두 값이 필수인지 보장하는 제약이 없다. 이러한 거래 의미와 처리 순서는 애플리케이션 규칙이다.
- `equipment_transfer_requests`의 DDL 제약은 FK, 상태 열의 허용 값, `CHECK(source_location_id<>destination_location_id)`이다. `SMALL_TOOL`, `AVAILABLE`, 타 현장 여부, Manager 권한 및 상태 전이는 DB 제약이 아니라 애플리케이션 규칙이다.

## 테이블 상세

### `users`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `user_id` | `user_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `username` | `username varchar(50) UNIQUE NOT NULL` |
| `password_hash` | `password_hash varchar(255) NOT NULL` |
| `role` | `role varchar(20) NOT NULL CHECK(role IN ('ADMIN','SITE_MANAGER','WORKER'))` |
| `full_name` | `full_name varchar(100) NOT NULL` |
| `email` | `email varchar(254) UNIQUE` |
| `created_at` | `created_at timestamptz NOT NULL DEFAULT now()` |

**테이블 제약·인덱스**
- `CREATE UNIQUE INDEX uq_single_admin ON users(role) WHERE role='ADMIN';`

### `sites`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `site_id` | `site_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `site_code` | `site_code varchar(20) UNIQUE NOT NULL` |
| `site_name` | `site_name varchar(150) NOT NULL` |
| `location` | `location varchar(200) NOT NULL` |
| `planned_start_date` | `planned_start_date date NOT NULL` |
| `planned_end_date` | `planned_end_date date NOT NULL CHECK(planned_end_date >= planned_start_date)` |
| `actual_start_date` | `actual_start_date date` |
| `actual_end_date` | `actual_end_date date` |
| `status` | `status varchar(20) NOT NULL DEFAULT 'PLANNING' CHECK(status IN ('PLANNING','IN_PROGRESS','COMPLETED','SUSPENDED'))` |
| `description` | `description text` |

### `site_manager_assignments`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `assignment_id` | `assignment_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `site_id` | `site_id integer NOT NULL REFERENCES sites(site_id) ON DELETE CASCADE` |
| `user_id` | `user_id integer NOT NULL UNIQUE REFERENCES users(user_id) ON DELETE CASCADE` |
| `assigned_at` | `assigned_at timestamptz NOT NULL DEFAULT now()` |

**테이블 제약·인덱스**
- `UNIQUE(site_id,user_id)`

### `work_stages`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `stage_id` | `stage_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `site_id` | `site_id integer NOT NULL REFERENCES sites(site_id) ON DELETE CASCADE` |
| `stage_name` | `stage_name varchar(150) NOT NULL` |
| `work_type` | `work_type varchar(100) NOT NULL` |
| `planned_start_date` | `planned_start_date date NOT NULL` |
| `planned_end_date` | `planned_end_date date NOT NULL CHECK(planned_end_date >= planned_start_date)` |
| `actual_start_date` | `actual_start_date date` |
| `actual_end_date` | `actual_end_date date` |
| `status` | `status varchar(20) NOT NULL DEFAULT 'WAITING' CHECK(status IN ('WAITING','IN_PROGRESS','COMPLETED','SUSPENDED'))` |
| `progress_percent` | `progress_percent numeric(5,2) NOT NULL DEFAULT 0 CHECK(progress_percent BETWEEN 0 AND 100)` |
| `description` | `description text` |

**테이블 제약·인덱스**
- `UNIQUE(site_id,stage_name)`
- `CREATE INDEX idx_work_stages_site_status ON work_stages(site_id,status,planned_end_date);`

### `drawings`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `drawing_id` | `drawing_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `stage_id` | `stage_id integer NOT NULL REFERENCES work_stages(stage_id) ON DELETE CASCADE` |
| `drawing_no` | `drawing_no varchar(80) NOT NULL` |
| `title` | `title varchar(200) NOT NULL` |
| `file_path` | `file_path varchar(500) NOT NULL` |
| `file_format` | `file_format varchar(20)` |
| `version` | `version integer NOT NULL DEFAULT 1 CHECK(version > 0)` |
| `uploaded_by` | `uploaded_by integer NOT NULL REFERENCES users(user_id)` |
| `uploaded_at` | `uploaded_at timestamptz NOT NULL DEFAULT now()` |
| `description` | `description text` |

**테이블 제약·인덱스**
- `UNIQUE(stage_id,drawing_no)`

### `materials`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `material_id` | `material_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `material_code` | `material_code varchar(50) UNIQUE NOT NULL` |
| `material_name` | `material_name varchar(150) NOT NULL` |
| `category` | `category varchar(100)` |
| `unit` | `unit varchar(20) NOT NULL` |
| `description` | `description text` |

### `inventory_locations`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `location_id` | `location_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `location_type` | `location_type varchar(20) NOT NULL CHECK(location_type IN ('CENTRAL','SITE'))` |
| `site_id` | `site_id integer UNIQUE REFERENCES sites(site_id) ON DELETE CASCADE` |
| `location_name` | `location_name varchar(150) NOT NULL` |
| `description` | `description text` |

**테이블 제약·인덱스**
- `CHECK((location_type='CENTRAL' AND site_id IS NULL) OR (location_type='SITE' AND site_id IS NOT NULL))`
- `CREATE UNIQUE INDEX uq_one_central_location ON inventory_locations(location_type) WHERE location_type='CENTRAL';`

### `inventory_balances`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `balance_id` | `balance_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `location_id` | `location_id integer NOT NULL REFERENCES inventory_locations(location_id) ON DELETE CASCADE` |
| `material_id` | `material_id integer NOT NULL REFERENCES materials(material_id)` |
| `quantity` | `quantity numeric(14,2) NOT NULL DEFAULT 0 CHECK(quantity >= 0)` |
| `last_updated` | `last_updated timestamptz NOT NULL DEFAULT now()` |

**테이블 제약·인덱스**
- `UNIQUE(location_id,material_id)`

### `stage_material_plans`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `plan_id` | `plan_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `stage_id` | `stage_id integer NOT NULL REFERENCES work_stages(stage_id) ON DELETE CASCADE` |
| `material_id` | `material_id integer NOT NULL REFERENCES materials(material_id)` |
| `planned_qty` | `planned_qty numeric(14,2) NOT NULL CHECK(planned_qty > 0)` |
| `notes` | `notes text` |

**테이블 제약·인덱스**
- `UNIQUE(stage_id,material_id)`

### `material_transactions`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `tx_id` | `tx_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `tx_type` | `tx_type varchar(20) NOT NULL CHECK(tx_type IN ('RECEIPT','DISPATCH','USAGE','TRANSFER'))` |
| `status` | `status varchar(20) NOT NULL DEFAULT 'COMPLETED' CHECK(status IN ('REQUESTED','COMPLETED','CANCELLED'))` |
| `from_location_id` | `from_location_id integer REFERENCES inventory_locations(location_id)` |
| `to_location_id` | `to_location_id integer REFERENCES inventory_locations(location_id)` |
| `stage_id` | `stage_id integer REFERENCES work_stages(stage_id)` |
| `material_id` | `material_id integer NOT NULL REFERENCES materials(material_id)` |
| `quantity` | `quantity numeric(14,2) NOT NULL CHECK(quantity > 0)` |
| `requested_by` | `requested_by integer NOT NULL REFERENCES users(user_id)` |
| `approved_by` | `approved_by integer REFERENCES users(user_id)` |
| `created_at` | `created_at timestamptz NOT NULL DEFAULT now()` |
| `approved_at` | `approved_at timestamptz` |
| `notes` | `notes text` |

**테이블 제약·인덱스**
- `CREATE INDEX idx_mat_tx_search ON material_transactions(created_at DESC,from_location_id,to_location_id,stage_id);`

### `material_requests`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `request_id` | `request_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `requester_user_id` | `requester_user_id integer NOT NULL REFERENCES users(user_id)` |
| `requester_site_id` | `requester_site_id integer NOT NULL REFERENCES sites(site_id)` |
| `stage_id` | `stage_id integer NOT NULL REFERENCES work_stages(stage_id)` |
| `material_id` | `material_id integer NOT NULL REFERENCES materials(material_id)` |
| `quantity` | `quantity numeric(14,2) NOT NULL CHECK(quantity>0)` |
| `source_location_id` | `source_location_id integer REFERENCES inventory_locations(location_id)` |
| `request_type` | `request_type varchar(20) NOT NULL CHECK(request_type IN ('CENTRAL','SITE_TRANSFER'))` |
| `status` | `status varchar(40) NOT NULL CHECK(status IN ('PENDING_MANAGER','PENDING_ALLOCATION','PARTIALLY_FULFILLED','PENDING_ADMIN','PENDING_SOURCE_MANAGER','PICKUP_AUTHORIZED','PENDING_DESTINATION_MANAGER','COMPLETED','REJECTED','CANCELLED'))` |
| `created_at` | `created_at timestamptz NOT NULL DEFAULT now()` |
| `completed_at` | `completed_at timestamptz` |
| `notes` | `notes text` |

### `material_request_allocations`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `allocation_id` | `allocation_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `request_id` | `request_id integer NOT NULL REFERENCES material_requests(request_id) ON DELETE CASCADE` |
| `source_location_id` | `source_location_id integer NOT NULL REFERENCES inventory_locations(location_id)` |
| `allocated_qty` | `allocated_qty numeric(14,2) NOT NULL CHECK(allocated_qty > 0)` |
| `status` | `status varchar(40) NOT NULL CHECK(status IN ('PENDING_SOURCE_MANAGER','PENDING_DESTINATION_MANAGER','COMPLETED','CANCELLED'))` |
| `source_approved_by` | `source_approved_by integer REFERENCES users(user_id)` |
| `received_by` | `received_by integer REFERENCES users(user_id)` |
| `created_at` | `created_at timestamptz NOT NULL DEFAULT now()` |
| `completed_at` | `completed_at timestamptz` |

**테이블 제약·인덱스**
- `UNIQUE(request_id, source_location_id)`
- `CREATE INDEX idx_material_allocation_source_pending ON material_request_allocations(source_location_id, status);`

### `material_request_actions`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `action_id` | `action_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `request_id` | `request_id integer NOT NULL REFERENCES material_requests(request_id) ON DELETE CASCADE` |
| `actor_user_id` | `actor_user_id integer NOT NULL REFERENCES users(user_id)` |
| `action_type` | `action_type varchar(40) NOT NULL CHECK(action_type IN ('CREATED','MANAGER_APPROVED','SOURCE_SELECTED','ADMIN_APPROVED','SOURCE_RELEASED','WORKER_PICKED_UP','DESTINATION_CONFIRMED','REJECTED','CANCELLED'))` |
| `action_at` | `action_at timestamptz NOT NULL DEFAULT now()` |
| `notes` | `notes text` |

### `central_procurement_requests`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `procurement_request_id` | `procurement_request_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `requester_user_id` | `requester_user_id integer NOT NULL REFERENCES users(user_id)` |
| `requester_site_id` | `requester_site_id integer NOT NULL REFERENCES sites(site_id)` |
| `stage_id` | `stage_id integer NOT NULL REFERENCES work_stages(stage_id)` |
| `material_id` | `material_id integer NOT NULL REFERENCES materials(material_id)` |
| `requested_qty` | `requested_qty numeric(14,2) NOT NULL CHECK(requested_qty > 0)` |
| `status` | `status varchar(20) NOT NULL DEFAULT 'PENDING_ADMIN' CHECK(status IN ('PENDING_ADMIN','COMPLETED','REJECTED','CANCELLED'))` |
| `notes` | `notes text` |
| `created_at` | `created_at timestamptz NOT NULL DEFAULT now()` |
| `fulfilled_by` | `fulfilled_by integer REFERENCES users(user_id)` |
| `receipt_tx_id` | `receipt_tx_id integer REFERENCES material_transactions(tx_id)` |
| `dispatch_tx_id` | `dispatch_tx_id integer REFERENCES material_transactions(tx_id)` |
| `completed_at` | `completed_at timestamptz` |

**테이블 제약·인덱스**
- `CREATE INDEX idx_procurement_pending ON central_procurement_requests(status,created_at DESC);`

### `manager_material_transfer_requests`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `manager_transfer_request_id` | `manager_transfer_request_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `requester_user_id` | `requester_user_id integer NOT NULL REFERENCES users(user_id)` |
| `requester_site_id` | `requester_site_id integer NOT NULL REFERENCES sites(site_id)` |
| `source_location_id` | `source_location_id integer NOT NULL REFERENCES inventory_locations(location_id)` |
| `destination_location_id` | `destination_location_id integer NOT NULL REFERENCES inventory_locations(location_id)` |
| `material_id` | `material_id integer NOT NULL REFERENCES materials(material_id)` |
| `requested_qty` | `requested_qty numeric(14,2) NOT NULL CHECK(requested_qty > 0)` |
| `status` | `status varchar(30) NOT NULL DEFAULT 'PENDING_SOURCE_MANAGER' CHECK(status IN ('PENDING_SOURCE_MANAGER','PENDING_DESTINATION_MANAGER','COMPLETED','REJECTED','CANCELLED'))` |
| `notes` | `notes text` |
| `created_at` | `created_at timestamptz NOT NULL DEFAULT now()` |
| `source_approved_by` | `source_approved_by integer REFERENCES users(user_id)` |
| `received_by` | `received_by integer REFERENCES users(user_id)` |
| `completed_at` | `completed_at timestamptz` |

**테이블 제약·인덱스**
- `CHECK(source_location_id <> destination_location_id)`
- `CREATE INDEX idx_manager_material_transfer_status ON manager_material_transfer_requests(status,created_at DESC);`

### `notifications`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `notification_id` | `notification_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `recipient_user_id` | `recipient_user_id integer NOT NULL REFERENCES users(user_id) ON DELETE CASCADE` |
| `actor_user_id` | `actor_user_id integer REFERENCES users(user_id)` |
| `notification_type` | `notification_type varchar(50) NOT NULL` |
| `title` | `title varchar(200) NOT NULL` |
| `message` | `message text NOT NULL` |
| `request_id` | `request_id integer REFERENCES material_requests(request_id) ON DELETE CASCADE` |
| `is_read` | `is_read boolean NOT NULL DEFAULT false` |
| `created_at` | `created_at timestamptz NOT NULL DEFAULT now()` |
| `read_at` | `read_at timestamptz` |

**테이블 제약·인덱스**
- `CREATE INDEX idx_notifications_unread ON notifications(recipient_user_id,created_at DESC) WHERE NOT is_read;`

### `equipment`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `equipment_id` | `equipment_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `asset_code` | `asset_code varchar(50) UNIQUE NOT NULL` |
| `equipment_name` | `equipment_name varchar(150) NOT NULL` |
| `category` | `category varchar(20) NOT NULL CHECK(category IN ('HEAVY','SMALL_TOOL'))` |
| `equipment_type` | `equipment_type varchar(100) NOT NULL` |
| `status` | `status varchar(20) NOT NULL DEFAULT 'AVAILABLE' CHECK(status IN ('AVAILABLE','RENTED','IN_TRANSIT','MAINTENANCE','RETIRED'))` |
| `current_location_id` | `current_location_id integer NOT NULL REFERENCES inventory_locations(location_id)` |
| `description` | `description text` |

### `equipment_transfer_requests`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `transfer_request_id` | `transfer_request_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `equipment_id` | `equipment_id integer NOT NULL REFERENCES equipment(equipment_id)` |
| `requester_site_id` | `requester_site_id integer NOT NULL REFERENCES sites(site_id)` |
| `source_location_id` | `source_location_id integer NOT NULL REFERENCES inventory_locations(location_id)` |
| `destination_location_id` | `destination_location_id integer NOT NULL REFERENCES inventory_locations(location_id)` |
| `requested_by` | `requested_by integer NOT NULL REFERENCES users(user_id)` |
| `source_confirmed_by` | `source_confirmed_by integer REFERENCES users(user_id)` |
| `status` | `status varchar(40) NOT NULL CHECK(status IN ('PENDING_SOURCE_MANAGER','PENDING_DESTINATION_RECEIPT','COMPLETED','REJECTED','CANCELLED'))` |
| `created_at` | `created_at timestamptz NOT NULL DEFAULT now()` |
| `completed_at` | `completed_at timestamptz` |
| `notes` | `notes text` |

**테이블 제약·인덱스**
- `CHECK(source_location_id<>destination_location_id)`

### `stage_equipment_plans`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `plan_id` | `plan_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `stage_id` | `stage_id integer NOT NULL REFERENCES work_stages(stage_id) ON DELETE CASCADE` |
| `equipment_type` | `equipment_type varchar(100) NOT NULL` |
| `category` | `category varchar(20) NOT NULL CHECK(category IN ('HEAVY','SMALL_TOOL'))` |
| `planned_count` | `planned_count integer NOT NULL CHECK(planned_count > 0)` |
| `notes` | `notes text` |

**테이블 제약·인덱스**
- `UNIQUE(stage_id,equipment_type,category)`

### `heavy_equipment_reservations`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `reservation_id` | `reservation_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `equipment_id` | `equipment_id integer NOT NULL REFERENCES equipment(equipment_id)` |
| `stage_id` | `stage_id integer NOT NULL REFERENCES work_stages(stage_id)` |
| `start_date` | `start_date date NOT NULL` |
| `end_date` | `end_date date NOT NULL CHECK(end_date >= start_date)` |
| `status` | `status varchar(20) NOT NULL DEFAULT 'REQUESTED' CHECK(status IN ('REQUESTED','APPROVED','REJECTED','IN_USE','RETURNED','CANCELLED'))` |
| `requested_by` | `requested_by integer NOT NULL REFERENCES users(user_id)` |
| `approved_by` | `approved_by integer REFERENCES users(user_id)` |
| `actual_return_date` | `actual_return_date date` |
| `rejection_reason` | `rejection_reason text` |
| `notes` | `notes text` |

**테이블 제약·인덱스**
- `ALTER TABLE heavy_equipment_reservations ADD CONSTRAINT excl_heavy_eq_period EXCLUDE USING gist (equipment_id WITH =, daterange(start_date,end_date,'[]') WITH &&) WHERE(status NOT IN ('CANCELLED','REJECTED'));`

### `tool_rentals`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `rental_id` | `rental_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `equipment_id` | `equipment_id integer NOT NULL REFERENCES equipment(equipment_id)` |
| `stage_id` | `stage_id integer NOT NULL REFERENCES work_stages(stage_id)` |
| `rented_by` | `rented_by integer NOT NULL REFERENCES users(user_id)` |
| `rented_at` | `rented_at timestamptz NOT NULL DEFAULT now()` |
| `returned_at` | `returned_at timestamptz` |
| `notes` | `notes text` |

**테이블 제약·인덱스**
- `CHECK(returned_at IS NULL OR returned_at>=rented_at)`
- `CREATE UNIQUE INDEX uq_tool_open_rental ON tool_rentals(equipment_id) WHERE returned_at IS NULL;`
- `CREATE INDEX idx_tool_rentals_stage_open ON tool_rentals(stage_id,rented_at) WHERE returned_at IS NULL;`

### `workers`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `worker_id` | `worker_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `user_id` | `user_id integer NOT NULL UNIQUE REFERENCES users(user_id) ON DELETE CASCADE` |
| `site_id` | `site_id integer NOT NULL REFERENCES sites(site_id)` |
| `worker_code` | `worker_code varchar(50) UNIQUE NOT NULL` |
| `worker_name` | `worker_name varchar(100) NOT NULL` |
| `trade` | `trade varchar(100) NOT NULL` |
| `phone` | `phone varchar(30)` |
| `is_available` | `is_available boolean NOT NULL DEFAULT true` |
| `notes` | `notes text` |

### `worker_equipment_requests`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `tool_request_id` | `tool_request_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `worker_user_id` | `worker_user_id integer NOT NULL REFERENCES users(user_id)` |
| `stage_id` | `stage_id integer NOT NULL REFERENCES work_stages(stage_id)` |
| `requested_equipment_name` | `requested_equipment_name varchar(150) NOT NULL` |
| `selected_equipment_id` | `selected_equipment_id integer REFERENCES equipment(equipment_id)` |
| `selected_source_location_id` | `selected_source_location_id integer REFERENCES inventory_locations(location_id)` |
| `destination_location_id` | `destination_location_id integer NOT NULL REFERENCES inventory_locations(location_id)` |
| `manager_approved_by` | `manager_approved_by integer REFERENCES users(user_id)` |
| `source_confirmed_by` | `source_confirmed_by integer REFERENCES users(user_id)` |
| `admin_approved_by` | `admin_approved_by integer REFERENCES users(user_id)` |
| `status` | `status varchar(40) NOT NULL CHECK(status IN ('PENDING_MANAGER','PENDING_SOURCE_MANAGER','PENDING_ADMIN','COMPLETED','REJECTED','CANCELLED'))` |
| `reason` | `reason text NOT NULL` |
| `rejection_reason` | `rejection_reason text` |
| `created_at` | `created_at timestamptz NOT NULL DEFAULT now()` |
| `completed_at` | `completed_at timestamptz` |

**테이블 제약·인덱스**
- `CHECK(selected_source_location_id IS NULL OR selected_source_location_id<>destination_location_id)`

### `stage_worker_plans`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `plan_id` | `plan_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `stage_id` | `stage_id integer NOT NULL REFERENCES work_stages(stage_id) ON DELETE CASCADE` |
| `trade` | `trade varchar(100) NOT NULL` |
| `planned_count` | `planned_count integer NOT NULL CHECK(planned_count>0)` |
| `notes` | `notes text` |

**테이블 제약·인덱스**
- `UNIQUE(stage_id,trade)`

### `worker_assignments`

| 컬럼 | 실제 DDL 정의 |
|---|---|
| `assignment_id` | `assignment_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `worker_id` | `worker_id integer NOT NULL REFERENCES workers(worker_id)` |
| `stage_id` | `stage_id integer NOT NULL REFERENCES work_stages(stage_id)` |
| `start_date` | `start_date date NOT NULL` |
| `end_date` | `end_date date NOT NULL CHECK(end_date>=start_date)` |
| `status` | `status varchar(20) NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ASSIGNED','ACTIVE','COMPLETED','CANCELLED'))` |
| `assigned_by` | `assigned_by integer NOT NULL REFERENCES users(user_id)` |
| `notes` | `notes text` |

**테이블 제약·인덱스**
- `ALTER TABLE worker_assignments ADD CONSTRAINT excl_worker_period EXCLUDE USING gist(worker_id WITH =, daterange(start_date,end_date,'[]') WITH &&) WHERE(status<>'CANCELLED');`

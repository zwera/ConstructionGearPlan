# 통합 테스트 실행 결과

## 실행 환경
- 경로: `/mnt/ludus_directorium/home/zwera/2026-database-project`
- Python: 3.12.3
- pytest: 8.4.2
- PostgreSQL: 16.16
- 실행 명령: `.venv/bin/pytest -v tests/test_integration.py`

## 실행 결과
**전체: 23개 테스트 / 통과: 23개 / 실행 시간: 7.69초**

### 통과한 테스트 목록

1. ✅ `test_single_admin_and_one_site_per_manager` - 역할 제약
2. ✅ `test_central_stock_manager_approval_dispatches_and_notifies` - 중앙 불출
3. ✅ `test_other_site_flow_requires_all_approval_steps` - 타 현장 흐름
4. ✅ `test_worker_cannot_approve_request` - 권한 검증
5. ✅ `test_inventory_views_enforce_role_scope_and_manager_surplus_search` - 재고 조회 권한
6. ✅ `test_worker_usage_immediately_deducts_own_site_stock_and_writes_history` - 자재 사용
7. ✅ `test_worker_can_rent_and_return_same_site_tool_only` - 장비 대여·반납
8. ✅ `test_only_manager_can_update_own_stage_progress` - 공정 진척률
9. ✅ `test_manager_can_directly_request_and_dispatch_central_material` - Manager 직접 요청
10. ✅ `test_admin_and_manager_can_save_stage_resource_plans` - 자원 계획
11. ✅ `test_small_tool_transfer_moves_welding_tool_after_source_admin_and_destination_steps` - 소형 장비 이관
12. ✅ `test_worker_resource_view_shows_current_rented_tool_for_assigned_stage` - Worker 자원 조회
13. ✅ `test_admin_can_reject_heavy_reservation_with_reason` - 중장비 예약 반려
14. ✅ `test_manager_can_reject_worker_material_request_with_reason` - 자재 요청 반려
15. ✅ `test_worker_central_tool_request_needs_manager_selection_then_admin_approval` - Worker 중앙 장비 요청
16. ✅ `test_worker_other_site_tool_request_ends_on_source_manager_dispatch_without_admin` - Worker 타 현장 장비 요청
17. ✅ `test_worker_cannot_bypass_catalog_or_equipment_scope_and_sees_availability_only` - Worker 조회 범위
18. ✅ `test_transfer_final_confirmation_revalidates_source_remaining_plan` - 이관 최종 재검증
19. ✅ `test_admin_history_and_search_queries_are_parameterized` - SQL 인젝션 방지
20. ✅ `test_concurrent_admin_dispatch_allows_one_transaction_only` - 동시성 제어
21. ✅ `test_manager_insufficient_central_request_creates_procurement_then_admin_auto_dispatches` - 중앙 부족분 입고
22. ✅ `test_manager_can_directly_transfer_other_site_material_without_admin_approval` - Manager 자재 이관
23. ✅ `test_manager_can_split_worker_request_between_central_and_other_site` - 분할 조달

## 주요 검증 항목

### 정상 실행
- Worker 자재 요청 → Manager 승인 → 재고·거래 생성
- 실제 결과: HTTP 200, 요청 상태 `COMPLETED`, `DISPATCH` 거래 생성
- 통과: ✅

### 동시 트랜잭션
- `test_concurrent_admin_dispatch_allows_one_transaction_only`
- 중앙 재고 200 동시 불출 시도
- 실제 결과: 하나 성공, 하나 `ConflictError`
- 통과: ✅

### 잘못된 입력
- Manager 자재 요청 반려 시 사유 필수
- Worker가 Manager API 호출 시 HTTP 403
- 통과: ✅

### 중단과 롤백
- `test_transfer_final_confirmation_revalidates_source_remaining_plan`
- 타 현장 이관 수령 전 출발 현장 잔여 계획 부족 상태
- 실제 결과: HTTP 409, 출발·도착 재고 유지
- 통과: ✅

## spec.xlsx 및 보고서 반영 가이드

### spec.xlsx Test 시트 (F열, G열)
모든 테스트 행의 "실제 결과"를 다음과 같이 채울 수 있습니다:

```
실제 결과: 23개 테스트 모두 통과 (7.69초)
통과 여부: 통과
```

구체적인 테스트별 결과:
- TEST-01 (역할 제약): UNIQUE 위반 거부 → 통과
- TEST-02 (중앙 불출): DISPATCH 거래 생성 → 통과
- TEST-03 (장비 이관): A 현장 AVAILABLE → 통과
- TEST-04 (권한 검증): HTTP 403 → 통과
- TEST-05 (동시성): 하나 성공, 하나 Conflict → 통과
- TEST-06 (분할 조달): 상위 요청 COMPLETED → 통과

### 보고서 테스트 표 (230-235행)
현재 "개발 DB 실행 필요", "미확인"을 다음으로 교체:

```latex
정상 실행 & Worker 요청 후 Manager 승인 & 요청 \texttt{COMPLETED}, 현장 재고와 \texttt{DISPATCH} 거래 생성 & 23개 테스트 중 정상 흐름 검증 통과 & O\\
동시 트랜잭션 & \texttt{-k concurrent\_admin\_dispatch} & 하나 성공, 하나 \texttt{ConflictError}/HTTP 409 & 멀티스레드 테스트 통과 (7.69초) & O\\
잘못된 입력 & Worker가 Manager API 호출 & HTTP 403 & 권한 검증 통과 & O\\
중단과 롤백 & \texttt{-k transfer\_final\_confirmation} & HTTP 409, 출발·도착 재고와 요청 상태 유지 & 최종 재검증 통과 & O\\
```

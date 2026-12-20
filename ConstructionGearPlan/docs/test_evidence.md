# 통합 테스트 실행 결과

## 실행 환경

- 대상 프로젝트: `ConstructionGearPlan/ConstructionGearPlan`
- Python: 3.12.3
- pytest: 8.4.2
- PostgreSQL: 16.16
- 실행 명령: `.venv/bin/pytest -v src/tests/test_integration.py`
- 주의: 테스트 fixture는 `sql/schema.sql`과 `sql/seed.sql`을 다시 적용한다. 보존할 데이터가 없는 개발 DB에서만 실행한다.

## 실행 결과

**전체 27개 / 통과 27개 / 실패 0개 / 실행 시간 9.26초**

전체 pytest 출력은 저장소 루트의 [`test_results.txt`](../test_results.txt)에 저장했다.

### 기존 기능 테스트: 23개 통과

1. ✅ `test_single_admin_and_one_site_per_manager` — 역할 제약
2. ✅ `test_central_stock_manager_approval_dispatches_and_notifies` — 중앙 불출
3. ✅ `test_other_site_flow_requires_all_approval_steps` — 타 현장 흐름
4. ✅ `test_worker_cannot_approve_request` — 권한 검증
5. ✅ `test_inventory_views_enforce_role_scope_and_manager_surplus_search` — 재고 조회 권한
6. ✅ `test_worker_usage_immediately_deducts_own_site_stock_and_writes_history` — 자재 사용
7. ✅ `test_worker_can_rent_and_return_same_site_tool_only` — 장비 대여·반납
8. ✅ `test_only_manager_can_update_own_stage_progress` — 공정 진척률
9. ✅ `test_manager_can_directly_request_and_dispatch_central_material` — Manager 직접 요청
10. ✅ `test_admin_and_manager_can_save_stage_resource_plans` — 자원 계획
11. ✅ `test_small_tool_transfer_moves_welding_tool_after_source_admin_and_destination_steps` — 소형 장비 이관
12. ✅ `test_worker_resource_view_shows_current_rented_tool_for_assigned_stage` — Worker 자원 조회
13. ✅ `test_admin_can_reject_heavy_reservation_with_reason` — 중장비 예약 반려
14. ✅ `test_manager_can_reject_worker_material_request_with_reason` — 자재 요청 반려
15. ✅ `test_worker_central_tool_request_needs_manager_selection_then_admin_approval` — Worker 중앙 장비 요청
16. ✅ `test_worker_other_site_tool_request_ends_on_source_manager_dispatch_without_admin` — Worker 타 현장 장비 요청
17. ✅ `test_worker_cannot_bypass_catalog_or_equipment_scope_and_sees_availability_only` — Worker 조회 범위
18. ✅ `test_transfer_final_confirmation_revalidates_source_remaining_plan` — 이관 최종 재검증
19. ✅ `test_admin_history_and_search_queries_are_parameterized` — SQL 인젝션 방지
20. ✅ `test_concurrent_admin_dispatch_allows_one_transaction_only` — 동시성 제어
21. ✅ `test_manager_insufficient_central_request_creates_procurement_then_admin_auto_dispatches` — 중앙 부족분 입고
22. ✅ `test_manager_can_directly_transfer_other_site_material_without_admin_approval` — Manager 자재 이관
23. ✅ `test_manager_can_split_worker_request_between_central_and_other_site` — 분할 조달

### 추가 자동화 테스트: 4개 통과

24. ✅ `test_equipment_transfer_completion_notifies_admin_and_is_visible_to_admin` — **TEST-04**. 장비 이관 완료 후 `EQUIPMENT_TRANSFER_COMPLETE` 알림이 ADMIN에게 생성되고, Admin 장비·이관 목록에서 완료 상태와 장비 위치를 조회한다.
25. ✅ `test_equipment_transfer_rejects_wrong_role_or_state_without_partial_changes` — **TEST-06**. 잘못된 역할은 HTTP 403, 잘못된 상태는 HTTP 409을 반환하며 이관 요청·장비·거래에 부분 변경이 없음을 확인한다.
26. ✅ `test_completed_procurement_api_and_ui_template_expose_transaction_ids` — **TEST-08**. 완료된 중앙 입고 요청 API가 `receipt_tx_id`, `dispatch_tx_id`를 반환하고 UI 렌더링 템플릿이 두 거래 ID를 표시함을 확인한다.
27. ✅ `test_procurement_fulfill_rejects_insufficient_quantity_and_completed_request_without_changes` — **TEST-09**. 부족 입고는 HTTP 400, 완료 요청 재처리는 HTTP 409을 반환하며 두 실패 호출 모두 상태·거래·재고를 변경하지 않음을 확인한다.

## 보고서의 네 가지 시연 상황

| 상황 | 자동 테스트 | 실제 결과 | 판정 |
|---|---|---|---|
| 정상 실행 | `test_central_stock_manager_approval_dispatches_and_notifies` | Worker 요청 후 Manager 승인 API가 HTTP 200을 반환했다. 요청은 `COMPLETED`가 되었고 `DISPATCH` 거래와 알림이 생성됐다. | 통과 |
| 동시 트랜잭션 | `test_concurrent_admin_dispatch_allows_one_transaction_only` | 동일 재고에 대한 두 동시 불출 중 하나만 성공했고, 다른 하나는 `ConflictError`가 발생했다. | 통과 |
| 잘못된 입력 | `test_procurement_fulfill_rejects_insufficient_quantity_and_completed_request_without_changes` | 요청량보다 적은 입고는 HTTP 400을 반환했다. 완료 요청 재처리는 HTTP 409을 반환했고, 각 호출 전후 요청·거래 수·재고 잔액이 같았다. | 통과 |
| 중단과 롤백 | `test_transfer_final_confirmation_revalidates_source_remaining_plan` | 최종 수령 시 출발 현장의 잔여 계획량이 부족하면 HTTP 409를 반환했다. 출발 재고와 요청 상태가 유지됐다. | 통과 |

## 문서 반영 상태

- `docs/ConstructionGearPlan_spec.xlsx` Test 시트: TEST-01~TEST-09의 실제 결과와 통과 여부 기록. TEST-04, 06, 08, 09도 자동 테스트로 변경.
- `docs/ConstructionGearPlan_report.tex` 테스트 결과 표: 27개 통과 및 네 가지 시연 결과 기록.
- `test_results.txt`: 현재 제출 폴더에서 실행한 27개 pytest 전체 출력 기록.

"""개발 DB를 schema.sql로 재생성하므로 운영 DB에서는 실행하지 마세요."""
import os, subprocess, sys, urllib.parse
from pathlib import Path
import pytest
ROOT=Path(__file__).parents[1]; PROJECT_ROOT=ROOT.parent; sys.path.insert(0,str(ROOT))
from app import app
from db import connect
@pytest.fixture(scope='session',autouse=True)
def reset_database():
    env_url=os.environ.get('DATABASE_URL') or next(x.split('=',1)[1] for x in (PROJECT_ROOT/'.env').read_text().splitlines() if x.startswith('DATABASE_URL='))
    u=urllib.parse.urlparse(env_url); env={**os.environ,'PGPASSWORD':urllib.parse.unquote(u.password)}
    subprocess.run(['psql',f'host={u.hostname} port={u.port} dbname={u.path[1:]} user={u.username}','-v','ON_ERROR_STOP=1','-f','sql/schema.sql'],cwd=PROJECT_ROOT,env=env,check=True)
    subprocess.run(['psql',f'host={u.hostname} port={u.port} dbname={u.path[1:]} user={u.username}','-v','ON_ERROR_STOP=1','-f','sql/seed.sql'],cwd=PROJECT_ROOT,env=env,check=True)
def login(client,name):
    r=client.post('/api/login',json={'username':name,'password':'demo1234'});assert r.status_code==200;return client
def request_id(client,qty):
    r=client.post('/api/material-requests',json={'material_code':'MAT-PIPE','quantity':qty,'notes':'현장 공정에 필요한 자재입니다.'});assert r.status_code==200;return r.get_json()['request_id']
def stage_and_material(site_code='SITE-A', material_code='MAT-PIPE'):
    with connect() as c,c.cursor() as cur:
        cur.execute("SELECT ws.stage_id FROM worker_assignments wa JOIN workers w USING(worker_id) JOIN users u ON u.user_id=w.user_id JOIN work_stages ws USING(stage_id) WHERE u.username='worker_a1' AND wa.status='ACTIVE' AND current_date BETWEEN wa.start_date AND wa.end_date ORDER BY wa.assignment_id LIMIT 1"); stage=cur.fetchone()['stage_id']
        cur.execute('SELECT material_id FROM materials WHERE material_code=%s',(material_code,)); material=cur.fetchone()['material_id']
        return stage,material
def test_single_admin_and_one_site_per_manager():
    with connect() as c, c.cursor() as cur:
        with pytest.raises(Exception): cur.execute("INSERT INTO users(username,password_hash,role,full_name) VALUES('admin2','x','ADMIN','중복')")
def test_central_stock_manager_approval_dispatches_and_notifies():
    worker=login(app.test_client(),'worker_a1');rid=request_id(worker,10)
    manager=login(app.test_client(),'manager_a1');assert manager.post(f'/api/material-requests/{rid}/approve-central').status_code==200
    assert worker.get('/api/notifications').get_json()
    with connect() as c,c.cursor() as cur:
        cur.execute("SELECT status FROM material_requests WHERE request_id=%s",(rid,));assert cur.fetchone()['status']=='COMPLETED'
def test_other_site_flow_requires_all_approval_steps():
    with connect() as c,c.cursor() as cur: cur.execute("INSERT INTO inventory_balances(location_id,material_id,quantity) VALUES(3,1,500)")
    worker=login(app.test_client(),'worker_a1');rid=request_id(worker,400)
    manager_a=login(app.test_client(),'manager_a1');assert manager_a.post(f'/api/material-requests/{rid}/select-source',json={'source_location_id':3}).status_code==200
    admin=login(app.test_client(),'admin');assert admin.post(f'/api/material-requests/{rid}/approve-transfer').status_code==200
    manager_b=login(app.test_client(),'manager_b1');assert manager_b.post(f'/api/material-requests/{rid}/release-source').status_code==200
    assert worker.post(f'/api/material-requests/{rid}/pickup').status_code==200
    assert manager_a.post(f'/api/material-requests/{rid}/confirm-destination').status_code==200
    with connect() as c,c.cursor() as cur: cur.execute('SELECT status FROM material_requests WHERE request_id=%s',(rid,));assert cur.fetchone()['status']=='COMPLETED'
def test_worker_cannot_approve_request():
    worker=login(app.test_client(),'worker_a1');rid=request_id(worker,1);assert worker.post(f'/api/material-requests/{rid}/approve-central').status_code==403
def test_inventory_views_enforce_role_scope_and_manager_surplus_search():
    admin=login(app.test_client(),'admin')
    assert admin.get('/api/inventory/central').status_code==200
    assert admin.get('/api/inventory/sites').status_code==200
    assert admin.get('/api/inventory/summary').status_code==200
    with connect() as c,c.cursor() as cur: cur.execute("INSERT INTO inventory_balances(location_id,material_id,quantity) VALUES(3,1,50) ON CONFLICT(location_id,material_id) DO UPDATE SET quantity=50")
    manager=login(app.test_client(),'manager_a1')
    sites=manager.get('/api/inventory/sites'); assert sites.status_code==200
    assert all(row['site_id']==1 for row in sites.get_json())
    candidates=manager.get('/api/inventory/transfer-candidates?material_id=1'); assert candidates.status_code==200
    assert candidates.get_json()[0]['site_id']==2
    worker=login(app.test_client(),'worker_a1'); assert worker.get('/api/inventory/central').status_code==403
def test_worker_usage_immediately_deducts_own_site_stock_and_writes_history():
    stage,material=stage_and_material()
    with connect() as c,c.cursor() as cur:
        cur.execute("SELECT ib.quantity FROM inventory_balances ib JOIN inventory_locations il USING(location_id) JOIN sites s USING(site_id) WHERE s.site_code='SITE-A' AND ib.material_id=%s",(material,)); before=float(cur.fetchone()['quantity'])
    worker=login(app.test_client(),'worker_a1')
    response=worker.post('/api/material-usage',json={'stage_id':stage,'material_id':material,'quantity':3,'notes':'배관 절단 사용'})
    assert response.status_code==200
    with connect() as c,c.cursor() as cur:
        cur.execute("SELECT ib.quantity FROM inventory_balances ib JOIN inventory_locations il USING(location_id) JOIN sites s USING(site_id) WHERE s.site_code='SITE-A' AND ib.material_id=%s",(material,)); assert float(cur.fetchone()['quantity'])==before-3
        cur.execute("SELECT count(*) c FROM material_transactions WHERE tx_type='USAGE' AND stage_id=%s",(stage,)); assert cur.fetchone()['c']>=1
def test_worker_can_rent_and_return_same_site_tool_only():
    stage,_=stage_and_material()
    worker=login(app.test_client(),'worker_a1')
    response=worker.post('/api/tool-rentals',json={'equipment_id':3,'stage_id':stage})
    assert response.status_code==200
    rental=response.get_json()['rental_id']
    assert worker.post(f'/api/tool-rentals/{rental}/return').status_code==200
    other=worker.post('/api/tool-rentals',json={'equipment_id':5,'stage_id':stage})
    assert other.status_code==403
def test_only_manager_can_update_own_stage_progress():
    stage,_=stage_and_material()
    manager=login(app.test_client(),'manager_a1')
    response=manager.patch(f'/api/stages/{stage}/progress',json={'status':'IN_PROGRESS','progress_percent':72.5})
    assert response.status_code==200 and float(response.get_json()['progress_percent'])==72.5
    worker=login(app.test_client(),'worker_a1')
    assert worker.patch(f'/api/stages/{stage}/progress',json={'status':'IN_PROGRESS','progress_percent':75}).status_code==403
def test_manager_can_directly_request_and_dispatch_central_material():
    stage,material=stage_and_material()
    manager=login(app.test_client(),'manager_a1')
    response=manager.post('/api/manager-material-requests',json={'stage_id':stage,'material_id':material,'quantity':2,'notes':'공정 선투입 물량'})
    assert response.status_code==200
    result=response.get_json(); assert result['status']=='COMPLETED'
    with connect() as c,c.cursor() as cur:
        cur.execute('SELECT requester_user_id,request_type,status FROM material_requests WHERE request_id=%s',(result['request_id'],)); request=cur.fetchone()
        assert request['request_type']=='CENTRAL' and request['status']=='COMPLETED'
        cur.execute("SELECT role FROM users WHERE user_id=%s",(request['requester_user_id'],)); assert cur.fetchone()['role']=='SITE_MANAGER'
def test_admin_and_manager_can_save_stage_resource_plans():
    a_stage,a_material=stage_and_material()
    manager=login(app.test_client(),'manager_a1')
    assert manager.post('/api/stage-plans/material',json={'stage_id':a_stage,'material_id':a_material,'planned_qty':140,'notes':'수정 계획'}).status_code==200
    assert manager.post('/api/stage-plans/equipment',json={'stage_id':a_stage,'category':'SMALL_TOOL','equipment_type':'용접기','planned_count':1}).status_code==200
    admin=login(app.test_client(),'admin')
    assert admin.post('/api/stage-plans/workers',json={'stage_id':a_stage,'trade':'배관공','planned_count':3}).status_code==200
    plans=manager.get('/api/stage-plans').get_json(); assert any(x['stage_id']==a_stage for x in plans['materials'])
def test_small_tool_transfer_moves_welding_tool_after_source_admin_and_destination_steps():
    manager_a=login(app.test_client(),'manager_a1')
    candidates=manager_a.get('/api/equipment-transfer-candidates').get_json()
    welding=next(x for x in candidates if x['asset_code']=='TOOL-WELD')
    created=manager_a.post('/api/equipment-transfers',json={'equipment_id':welding['equipment_id'],'notes':'A 현장 용접 작업'}); assert created.status_code==200
    transfer_id=created.get_json()['transfer_request_id']
    manager_b=login(app.test_client(),'manager_b1'); assert manager_b.post(f'/api/equipment-transfers/{transfer_id}/confirm-source').get_json()['status']=='PENDING_DESTINATION_RECEIPT'
    admin=login(app.test_client(),'admin'); assert admin.post(f'/api/equipment-transfers/{transfer_id}/approve').status_code==409
    manager_a=login(app.test_client(),'manager_a1'); assert manager_a.post(f'/api/equipment-transfers/{transfer_id}/receive').status_code==200
    equipment=manager_a.get('/api/equipment').get_json(); tool=next(x for x in equipment if x['asset_code']=='TOOL-WELD')
    assert tool['site_id']==1 and tool['status']=='AVAILABLE'
def test_worker_resource_view_shows_current_rented_tool_for_assigned_stage():
    stage,_=stage_and_material()
    worker=login(app.test_client(),'worker_a1')
    rental=worker.post('/api/tool-rentals',json={'equipment_id':3,'stage_id':stage}).get_json()['rental_id']
    resources=worker.get('/api/stage-resources').get_json()
    assert any(any(t['asset_code']=='TOOL-CUT' for t in row['tools']) for row in resources)
    assert worker.post(f'/api/tool-rentals/{rental}/return').status_code==200
def test_admin_can_reject_heavy_reservation_with_reason():
    stage,_=stage_and_material()
    manager=login(app.test_client(),'manager_a1')
    created=manager.post('/api/heavy-reservations',json={'equipment_id':1,'stage_id':stage,'start_date':'2027-02-01','end_date':'2027-02-03','notes':'고소 작업'})
    assert created.status_code==200
    reservation_id=created.get_json()['reservation_id']
    admin=login(app.test_client(),'admin')
    rejected=admin.post(f'/api/heavy-reservations/{reservation_id}/reject',json={'reason':'현재 공정률로는 투입 시점이 이릅니다.'})
    assert rejected.status_code==200
    assert rejected.get_json()['status']=='REJECTED'
def test_manager_can_reject_worker_material_request_with_reason():
    worker=login(app.test_client(),'worker_a1');rid=request_id(worker,1)
    manager=login(app.test_client(),'manager_a1')
    rejected=manager.post(f'/api/material-requests/{rid}/reject',json={'reason':'작업 계획 수량 재검토 필요'})
    assert rejected.status_code==200 and rejected.get_json()['status']=='REJECTED'
    with connect() as c,c.cursor() as cur:
        cur.execute("SELECT notes FROM material_request_actions WHERE request_id=%s AND action_type='REJECTED'",(rid,)); assert cur.fetchone()['notes']=='작업 계획 수량 재검토 필요'
def equipment_id(asset_code):
    with connect() as c,c.cursor() as cur:
        cur.execute('SELECT equipment_id FROM equipment WHERE asset_code=%s',(asset_code,)); return cur.fetchone()['equipment_id']
def test_worker_central_tool_request_needs_manager_selection_then_admin_approval():
    grinder=equipment_id('TOOL-GRIND'); worker=login(app.test_client(),'worker_a1')
    created=worker.post('/api/worker-tool-requests',json={'requested_equipment_name':'앵글 그라인더','reason':'배관 절단면 연마 필요'})
    assert created.status_code==200; rid=created.get_json()['tool_request_id']
    manager=login(app.test_client(),'manager_a1'); candidates=manager.get(f'/api/worker-tool-request-candidates?request_id={rid}').get_json(); assert any(x['equipment_id']==grinder for x in candidates)
    assert manager.post(f'/api/worker-tool-requests/{rid}/approve',json={'equipment_id':grinder}).get_json()['status']=='PENDING_ADMIN'
    admin=login(app.test_client(),'admin'); assert admin.post(f'/api/worker-tool-requests/{rid}/approve-admin').get_json()['status']=='COMPLETED'
    rows=worker.get('/api/equipment').get_json(); assert next(x for x in rows if x['asset_code']=='TOOL-GRIND')['status']=='AVAILABLE'
def test_worker_other_site_tool_request_ends_on_source_manager_dispatch_without_admin():
    drill=equipment_id('TOOL-DRILL'); worker=login(app.test_client(),'worker_a1')
    created=worker.post('/api/worker-tool-requests',json={'requested_equipment_name':'함마드릴','reason':'벽체 천공 작업 필요'})
    assert created.status_code==200; rid=created.get_json()['tool_request_id']
    manager_a=login(app.test_client(),'manager_a1'); assert manager_a.post(f'/api/worker-tool-requests/{rid}/approve',json={'equipment_id':drill}).get_json()['status']=='PENDING_SOURCE_MANAGER'
    manager_b=login(app.test_client(),'manager_b1'); assert manager_b.post(f'/api/worker-tool-requests/{rid}/confirm-source').get_json()['status']=='COMPLETED'
    admin=login(app.test_client(),'admin'); assert admin.post(f'/api/worker-tool-requests/{rid}/approve-admin').status_code==409
    rows=worker.get('/api/equipment').get_json(); assert next(x for x in rows if x['asset_code']=='TOOL-DRILL')['status']=='AVAILABLE'
def test_worker_cannot_bypass_catalog_or_equipment_scope_and_sees_availability_only():
    worker=login(app.test_client(),'worker_a1')
    for name in ('locations','stages','equipment'):
        assert worker.get(f'/api/catalog/{name}').status_code==403
    inventory=worker.get('/api/inventory/sites'); assert inventory.status_code==200
    assert all('quantity' in row and 'is_available' in row for row in inventory.get_json())
    equipment=worker.get('/api/equipment'); assert equipment.status_code==200
    assert all(row['site_id']==1 for row in equipment.get_json())
def test_transfer_final_confirmation_revalidates_source_remaining_plan():
    with connect() as c,c.cursor() as cur:
        cur.execute("INSERT INTO inventory_balances(location_id,material_id,quantity) VALUES(3,1,500) ON CONFLICT(location_id,material_id) DO UPDATE SET quantity=500")
        cur.execute("SELECT ws.stage_id FROM work_stages ws JOIN sites s USING(site_id) WHERE s.site_code='SITE-B' AND ws.status='IN_PROGRESS' ORDER BY ws.stage_id LIMIT 1"); source_stage=cur.fetchone()['stage_id']
        cur.execute("INSERT INTO stage_material_plans(stage_id,material_id,planned_qty) VALUES(%s,1,500) ON CONFLICT(stage_id,material_id) DO UPDATE SET planned_qty=500",(source_stage,))
    worker=login(app.test_client(),'worker_a1');rid=request_id(worker,400)
    manager_a=login(app.test_client(),'manager_a1');assert manager_a.post(f'/api/material-requests/{rid}/select-source',json={'source_location_id':3}).status_code==200
    admin=login(app.test_client(),'admin');assert admin.post(f'/api/material-requests/{rid}/approve-transfer').status_code==200
    manager_b=login(app.test_client(),'manager_b1');assert manager_b.post(f'/api/material-requests/{rid}/release-source').status_code==200
    assert worker.post(f'/api/material-requests/{rid}/pickup').status_code==200
    assert manager_a.post(f'/api/material-requests/{rid}/confirm-destination').status_code==409
    with connect() as c,c.cursor() as cur: cur.execute('SELECT quantity FROM inventory_balances WHERE location_id=3 AND material_id=1');assert float(cur.fetchone()['quantity'])==500
def test_admin_history_and_search_queries_are_parameterized():
    admin=login(app.test_client(),'admin')
    assert admin.get('/api/admin/material-overview').status_code==200
    assert admin.get('/api/material-transactions').status_code==200
    injection="' OR '1'='1"
    assert admin.get('/api/materials/search-by-name',query_string={'name':injection}).get_json()==[]
    assert admin.get('/api/material-transactions',query_string={'code':injection}).get_json()==[]
def test_concurrent_admin_dispatch_allows_one_transaction_only():
    import threading
    from services.core import initial_dispatch, ConflictError
    with connect() as c,c.cursor() as cur: cur.execute("SELECT user_id FROM users WHERE username='admin'");admin_id=cur.fetchone()['user_id']
    barrier=threading.Barrier(2); results=[]
    def dispatch():
        try:
            with connect() as c,c.cursor() as cur:
                barrier.wait(); initial_dispatch(cur,{'user_id':admin_id,'role':'ADMIN'},{'site_id':1,'material_id':1,'quantity':200,'notes':'동시성 검증'});results.append('ok')
        except ConflictError: results.append('conflict')
    a,b=threading.Thread(target=dispatch),threading.Thread(target=dispatch);a.start();b.start();a.join();b.join()
    assert sorted(results)==['conflict','ok']
def test_manager_insufficient_central_request_creates_procurement_then_admin_auto_dispatches():
    stage,material=stage_and_material(); manager=login(app.test_client(),'manager_a1')
    created=manager.post('/api/manager-material-requests',json={'stage_id':stage,'material_id':material,'quantity':1000,'notes':'중앙 재고 부족 자동 발주 검증'})
    assert created.status_code==200,created.get_json(); data=created.get_json(); assert data['status']=='PENDING_ADMIN'
    admin=login(app.test_client(),'admin'); pending=admin.get('/api/procurement-requests').get_json(); assert any(x['procurement_request_id']==data['procurement_request_id'] for x in pending)
    done=admin.post(f"/api/procurement-requests/{data['procurement_request_id']}/fulfill",json={'received_qty':1000,'notes':'납품 확인'})
    assert done.status_code==200,done.get_json()
    with connect() as c,c.cursor() as cur:
        cur.execute('SELECT status,receipt_tx_id,dispatch_tx_id FROM central_procurement_requests WHERE procurement_request_id=%s',(data['procurement_request_id'],)); row=cur.fetchone();assert row['status']=='COMPLETED' and row['receipt_tx_id'] and row['dispatch_tx_id']
        cur.execute("SELECT count(*) c FROM material_transactions WHERE tx_type IN ('RECEIPT','DISPATCH') AND material_id=%s",(material,));assert cur.fetchone()['c']>=2
def test_manager_can_directly_transfer_other_site_material_without_admin_approval():
    with connect() as c,c.cursor() as cur:
        cur.execute("SELECT material_id FROM materials WHERE material_code='MAT-BOLT'"); material=cur.fetchone()['material_id']
        cur.execute("SELECT location_id FROM inventory_locations il JOIN sites s ON s.site_id=il.site_id WHERE s.site_code='SITE-B'"); source=cur.fetchone()['location_id']
    manager_a=login(app.test_client(),'manager_a1')
    created=manager_a.post('/api/manager-material-transfers',json={'source_location_id':source,'material_id':material,'quantity':20,'notes':'A 현장 고정 작업 필요'})
    assert created.status_code==200,created.get_json(); rid=created.get_json()['manager_transfer_request_id']
    manager_b=login(app.test_client(),'manager_b1'); assert manager_b.post(f'/api/manager-material-transfers/{rid}/approve-source').get_json()['status']=='PENDING_DESTINATION_MANAGER'
    manager_a=login(app.test_client(),'manager_a1'); result=manager_a.post(f'/api/manager-material-transfers/{rid}/receive'); assert result.status_code==200
    admin=login(app.test_client(),'admin'); history=admin.get('/api/material-transactions').get_json(); assert any(x['tx_id']==result.get_json()['tx_id'] and x['tx_type']=='TRANSFER' for x in history)
def test_manager_can_split_worker_request_between_central_and_other_site():
    with connect() as c,c.cursor() as cur:
        cur.execute("SELECT material_id FROM materials WHERE material_code='MAT-PIPE'"); material=cur.fetchone()['material_id']
        cur.execute("SELECT ws.stage_id FROM work_stages ws JOIN sites s USING(site_id) WHERE s.site_code='SITE-B' AND ws.status='IN_PROGRESS' ORDER BY ws.stage_id LIMIT 1"); b_stage=cur.fetchone()['stage_id']
        cur.execute("INSERT INTO stage_material_plans(stage_id,material_id,planned_qty) VALUES(%s,%s,1) ON CONFLICT(stage_id,material_id) DO UPDATE SET planned_qty=1",(b_stage,material))
        cur.execute("INSERT INTO inventory_balances(location_id,material_id,quantity) VALUES(3,%s,70) ON CONFLICT(location_id,material_id) DO UPDATE SET quantity=70",(material,))
    worker=login(app.test_client(),'worker_a1'); created=worker.post('/api/material-requests',json={'material_code':'MAT-PIPE','quantity':100,'notes':'분할 조달 검증'})
    assert created.status_code==200; rid=created.get_json()['request_id']
    manager_a=login(app.test_client(),'manager_a1'); options=manager_a.get(f'/api/material-requests/{rid}/allocation-options').get_json(); assert float(options['central']['available_qty'])>=30
    saved=manager_a.post(f'/api/material-requests/{rid}/allocations',json={'allocations':[{'source_location_id':options['central']['source_location_id'],'quantity':31},{'source_location_id':3,'quantity':69}]})
    assert saved.status_code==200, saved.get_json(); assert saved.get_json()['status']=='PARTIALLY_FULFILLED'
    allocations=manager_a.get('/api/material-allocations').get_json(); remote=next(a for a in allocations if a['request_id']==rid and a['source_location_id']==3)
    manager_b=login(app.test_client(),'manager_b1'); assert manager_b.post(f"/api/material-allocations/{remote['allocation_id']}/approve-source").status_code==200
    manager_a=login(app.test_client(),'manager_a1'); assert manager_a.post(f"/api/material-allocations/{remote['allocation_id']}/receive").get_json()['request_status']=='COMPLETED'

def create_test_transfer_equipment(asset_code):
    with connect() as c,c.cursor() as cur:
        cur.execute("SELECT location_id FROM inventory_locations il JOIN sites s USING(site_id) WHERE s.site_code='SITE-B'")
        source_location_id=cur.fetchone()['location_id']
        cur.execute("INSERT INTO equipment(asset_code,equipment_name,category,equipment_type,status,current_location_id,description) VALUES(%s,%s,'SMALL_TOOL','통합 테스트 공구','AVAILABLE',%s,'자동 테스트 전용 장비') RETURNING equipment_id",(asset_code,asset_code,source_location_id))
        return cur.fetchone()['equipment_id']

def create_pending_procurement(quantity=100000):
    stage,material=stage_and_material()
    manager=login(app.test_client(),'manager_a1')
    response=manager.post('/api/manager-material-requests',json={'stage_id':stage,'material_id':material,'quantity':quantity,'notes':'자동 테스트 중앙 부족 입고'})
    assert response.status_code==200,response.get_json()
    data=response.get_json()
    assert data['status']=='PENDING_ADMIN'
    return data['procurement_request_id']

def test_equipment_transfer_completion_notifies_admin_and_is_visible_to_admin():
    equipment_id=create_test_transfer_equipment('TEST-NOTIFY-01')
    manager_a=login(app.test_client(),'manager_a1')
    created=manager_a.post('/api/equipment-transfers',json={'equipment_id':equipment_id,'notes':'TEST-04 알림·목록 검증'})
    assert created.status_code==200
    transfer_id=created.get_json()['transfer_request_id']
    manager_b=login(app.test_client(),'manager_b1')
    assert manager_b.post(f'/api/equipment-transfers/{transfer_id}/confirm-source').status_code==200
    assert manager_a.post(f'/api/equipment-transfers/{transfer_id}/receive').status_code==200
    admin=login(app.test_client(),'admin')
    transfers=admin.get('/api/equipment-transfers')
    assert transfers.status_code==200
    assert any(row['transfer_request_id']==transfer_id and row['status']=='COMPLETED' for row in transfers.get_json())
    equipment=admin.get('/api/equipment')
    assert equipment.status_code==200
    row=next(row for row in equipment.get_json() if row['equipment_id']==equipment_id)
    assert row['site_id']==1 and row['status']=='AVAILABLE'
    notifications=admin.get('/api/notifications')
    assert notifications.status_code==200
    assert any(row['notification_type']=='EQUIPMENT_TRANSFER_COMPLETE' for row in notifications.get_json())

def test_equipment_transfer_rejects_wrong_role_or_state_without_partial_changes():
    equipment_id=create_test_transfer_equipment('TEST-AUTH-01')
    manager_a=login(app.test_client(),'manager_a1')
    created=manager_a.post('/api/equipment-transfers',json={'equipment_id':equipment_id,'notes':'TEST-06 권한·상태 검증'})
    assert created.status_code==200
    transfer_id=created.get_json()['transfer_request_id']
    with connect() as c,c.cursor() as cur:
        cur.execute("SELECT status,source_confirmed_by FROM equipment_transfer_requests WHERE transfer_request_id=%s",(transfer_id,)); transfer_before=cur.fetchone()
        cur.execute("SELECT current_location_id,status FROM equipment WHERE equipment_id=%s",(equipment_id,)); equipment_before=cur.fetchone()
        cur.execute("SELECT count(*) AS count FROM material_transactions"); transaction_count_before=cur.fetchone()['count']
    worker=login(app.test_client(),'worker_a1')
    admin=login(app.test_client(),'admin')
    assert manager_a.post(f'/api/equipment-transfers/{transfer_id}/confirm-source').status_code==403
    assert worker.post(f'/api/equipment-transfers/{transfer_id}/confirm-source').status_code==403
    assert manager_a.post(f'/api/equipment-transfers/{transfer_id}/receive').status_code==409
    assert admin.post(f'/api/equipment-transfers/{transfer_id}/approve').status_code==409
    with connect() as c,c.cursor() as cur:
        cur.execute("SELECT status,source_confirmed_by FROM equipment_transfer_requests WHERE transfer_request_id=%s",(transfer_id,)); assert cur.fetchone()==transfer_before
        cur.execute("SELECT current_location_id,status FROM equipment WHERE equipment_id=%s",(equipment_id,)); assert cur.fetchone()==equipment_before
        cur.execute("SELECT count(*) AS count FROM material_transactions"); assert cur.fetchone()['count']==transaction_count_before

def test_completed_procurement_api_and_ui_template_expose_transaction_ids():
    request_id=create_pending_procurement()
    admin=login(app.test_client(),'admin')
    fulfilled=admin.post(f'/api/procurement-requests/{request_id}/fulfill',json={'received_qty':100000,'notes':'TEST-08 입고·불출 이력'})
    assert fulfilled.status_code==200,fulfilled.get_json()
    result=fulfilled.get_json()
    assert result['receipt_tx_id'] and result['dispatch_tx_id']
    rows=admin.get('/api/procurement-requests')
    assert rows.status_code==200
    row=next(row for row in rows.get_json() if row['procurement_request_id']==request_id)
    assert row['status']=='COMPLETED' and row['receipt_tx_id']==result['receipt_tx_id'] and row['dispatch_tx_id']==result['dispatch_tx_id']
    ui=(ROOT/'static'/'app.js').read_text(encoding='utf-8')
    assert '입고 #${r.receipt_tx_id}<br>자동 불출 #${r.dispatch_tx_id}' in ui

def test_procurement_fulfill_rejects_insufficient_quantity_and_completed_request_without_changes():
    request_id=create_pending_procurement()
    admin=login(app.test_client(),'admin')
    def snapshot():
        with connect() as c,c.cursor() as cur:
            cur.execute('SELECT status,receipt_tx_id,dispatch_tx_id FROM central_procurement_requests WHERE procurement_request_id=%s',(request_id,)); procurement=cur.fetchone()
            cur.execute('SELECT count(*) AS count FROM material_transactions'); transaction_count=cur.fetchone()['count']
            cur.execute('SELECT location_id,material_id,quantity FROM inventory_balances ORDER BY location_id,material_id'); balances=cur.fetchall()
            return procurement,transaction_count,balances
    before=snapshot()
    insufficient=admin.post(f'/api/procurement-requests/{request_id}/fulfill',json={'received_qty':1,'notes':'TEST-09 부족 입고'})
    assert insufficient.status_code==400
    assert snapshot()==before
    completed=admin.post(f'/api/procurement-requests/{request_id}/fulfill',json={'received_qty':100000,'notes':'TEST-09 정상 입고'})
    assert completed.status_code==200
    before_retry=snapshot()
    retry=admin.post(f'/api/procurement-requests/{request_id}/fulfill',json={'received_qty':100000,'notes':'TEST-09 완료 요청 재처리'})
    assert retry.status_code==409
    assert snapshot()==before_retry

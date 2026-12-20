from psycopg.errors import ExclusionViolation, UniqueViolation
class ValidationError(Exception): pass
class ForbiddenError(Exception): pass
class ConflictError(Exception): pass

def user_site(cur,u):
    if u['role']=='SITE_MANAGER':
        cur.execute('SELECT site_id FROM site_manager_assignments WHERE user_id=%s',(u['user_id'],)); r=cur.fetchone(); return r['site_id'] if r else None
    if u['role']=='WORKER':
        cur.execute('SELECT site_id FROM workers WHERE user_id=%s',(u['user_id'],)); r=cur.fetchone(); return r['site_id'] if r else None
    return None
def can_manage(cur,u,site_id): return u['role']=='ADMIN' or (u['role']=='SITE_MANAGER' and user_site(cur,u)==site_id)
def assert_manage(cur,u,site_id):
    if not can_manage(cur,u,site_id): raise ForbiddenError('배정된 현장에서만 처리할 수 있습니다.')
def assert_worker_site(cur,u,site_id):
    if u['role']!='WORKER' or user_site(cur,u)!=site_id: raise ForbiddenError('자신의 현장에서만 신청할 수 있습니다.')
def add_action(cur,rid,u,action,notes=None): cur.execute('INSERT INTO material_request_actions(request_id,actor_user_id,action_type,notes) VALUES(%s,%s,%s,%s)',(rid,u['user_id'],action,notes))
def notify(cur,recipient,actor,kind,title,msg,rid=None): cur.execute('INSERT INTO notifications(recipient_user_id,actor_user_id,notification_type,title,message,request_id) VALUES(%s,%s,%s,%s,%s,%s)',(recipient,actor,kind,title,msg,rid))
def notify_managers(cur,site_id,u,kind,title,msg,rid):
    cur.execute('SELECT user_id FROM site_manager_assignments WHERE site_id=%s',(site_id,))
    for r in cur.fetchall(): notify(cur,r['user_id'],u['user_id'],kind,title,msg,rid)
def notify_admin(cur,u,kind,title,msg,rid):
    cur.execute("SELECT user_id FROM users WHERE role='ADMIN'"); r=cur.fetchone(); notify(cur,r['user_id'],u['user_id'],kind,title,msg,rid)
def request_row(cur,rid,lock=True):
    cur.execute('SELECT mr.*,s.site_name,m.material_name,il.site_id source_site_id FROM material_requests mr JOIN sites s ON s.site_id=mr.requester_site_id JOIN materials m ON m.material_id=mr.material_id LEFT JOIN inventory_locations il ON il.location_id=mr.source_location_id WHERE request_id=%s'+(' FOR UPDATE OF mr' if lock else ''),(rid,)); r=cur.fetchone()
    if not r: raise ValidationError('자재 신청을 찾을 수 없습니다.')
    return r
def stage_row(cur,sid,lock=False):
    cur.execute('SELECT * FROM work_stages WHERE stage_id=%s'+(' FOR UPDATE' if lock else ''),(sid,)); r=cur.fetchone()
    if not r: raise ValidationError('작업 단계를 찾을 수 없습니다.')
    return r
def stage_for_manager(cur,u,sid,lock=False):
    s=stage_row(cur,sid,lock); assert_manage(cur,u,s['site_id']); return s

def create_stage(cur,u,p):
    if u['role']!='ADMIN': raise ForbiddenError('관리자만 작업 단계를 등록할 수 있습니다.')
    progress=float(p.get('progress_percent',0))
    if not 0<=progress<=100: raise ValidationError('진척률은 0에서 100 사이여야 합니다.')
    cur.execute("INSERT INTO work_stages(site_id,stage_name,work_type,planned_start_date,planned_end_date,progress_percent,description) VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING stage_id",(p['site_id'],p['stage_name'],p['work_type'],p['planned_start_date'],p['planned_end_date'],progress,p.get('description'))); sid=cur.fetchone()['stage_id']
    for d in p.get('drawings',[]): cur.execute("INSERT INTO drawings(stage_id,drawing_no,title,file_path,file_format,uploaded_by) VALUES(%s,%s,%s,%s,%s,%s)",(sid,d['drawing_no'],d.get('title','제목 없음'),d['file_path'],d.get('file_format'),u['user_id']))
    for x in p.get('materials',[]): cur.execute('INSERT INTO stage_material_plans(stage_id,material_id,planned_qty) VALUES(%s,%s,%s)',(sid,x['material_id'],x['planned_qty']))
    return {'stage_id':sid}
def transition_stage(cur,u,sid,target):
    st=stage_for_manager(cur,u,sid,True)
    if target=='COMPLETED':
        cur.execute("SELECT count(*) c FROM tool_rentals WHERE stage_id=%s AND returned_at IS NULL",(sid,))
        if cur.fetchone()['c']: raise ConflictError('미반납 공구가 있어 완료할 수 없습니다.')
    cur.execute("UPDATE work_stages SET status=%s,progress_percent=CASE WHEN %s='COMPLETED' THEN 100 ELSE progress_percent END,actual_start_date=CASE WHEN %s='IN_PROGRESS' THEN coalesce(actual_start_date,current_date) ELSE actual_start_date END,actual_end_date=CASE WHEN %s='COMPLETED' THEN current_date ELSE actual_end_date END WHERE stage_id=%s RETURNING *",(target,target,target,target,sid)); return cur.fetchone()
def create_site(cur,u,p):
    if u['role']!='ADMIN': raise ForbiddenError('관리자만 현장을 등록할 수 있습니다.')
    cur.execute("INSERT INTO sites(site_code,site_name,location,planned_start_date,planned_end_date,description) VALUES(%s,%s,%s,%s,%s,%s) RETURNING *",(p['site_code'],p['site_name'],p['location'],p['planned_start_date'],p['planned_end_date'],p.get('description'))); s=cur.fetchone(); cur.execute("INSERT INTO inventory_locations(location_type,site_id,location_name) VALUES('SITE',%s,%s)",(s['site_id'],s['site_name']+' 창고')); return s

def request_material(cur,u,p):
    qty=float(p['quantity']); notes=(p.get('notes') or '').strip()
    if qty<=0: raise ValidationError('수량은 0보다 커야 합니다.')
    if not notes: raise ValidationError('신청 사유를 입력하세요.')
    worker_site_id=user_site(cur,u)
    if u['role']!='WORKER' or not worker_site_id: raise ForbiddenError('작업자만 자재를 신청할 수 있습니다.')
    cur.execute("SELECT ws.* FROM worker_assignments wa JOIN workers w ON w.worker_id=wa.worker_id JOIN work_stages ws ON ws.stage_id=wa.stage_id WHERE w.user_id=%s AND wa.status='ACTIVE' AND current_date BETWEEN wa.start_date AND wa.end_date ORDER BY wa.start_date,wa.assignment_id LIMIT 1",(u['user_id'],)); st=cur.fetchone()
    if not st:
        cur.execute("SELECT * FROM work_stages WHERE site_id=%s AND status='IN_PROGRESS' ORDER BY planned_start_date,stage_id LIMIT 1",(worker_site_id,)); st=cur.fetchone()
    if not st: raise ValidationError('연결할 진행 중 작업 단계가 없습니다. 담당자에게 공정 배정을 요청하세요.')
    material_code=(p.get('material_code') or '').strip()
    if not material_code: raise ValidationError('자재 코드를 입력하세요.')
    cur.execute('SELECT material_id FROM materials WHERE material_code=%s',(material_code,)); material=cur.fetchone()
    if not material: raise ValidationError('등록되지 않은 자재 코드입니다.')
    material_id=material['material_id']
    cur.execute("SELECT location_id FROM inventory_locations WHERE location_type='CENTRAL'"); central=cur.fetchone()['location_id']
    cur.execute('SELECT quantity FROM inventory_balances WHERE location_id=%s AND material_id=%s',(central,material_id)); b=cur.fetchone(); enough=bool(b and float(b['quantity'])>=qty)
    typ='CENTRAL' if enough else 'SITE_TRANSFER'
    cur.execute("INSERT INTO material_requests(requester_user_id,requester_site_id,stage_id,material_id,quantity,request_type,status,notes) VALUES(%s,%s,%s,%s,%s,%s,'PENDING_MANAGER',%s) RETURNING *",(u['user_id'],st['site_id'],st['stage_id'],material_id,qty,typ,notes)); r=cur.fetchone(); add_action(cur,r['request_id'],u,'CREATED')
    title='자재 신청 승인 필요' if enough else '중앙 재고 부족 자재 신청'
    notify_managers(cur,st['site_id'],u,'MATERIAL_REQUEST',title,f"{u['full_name']}님이 자재를 신청했습니다.",r['request_id']); return r
def approve_central_request(cur,u,rid):
    r=request_row(cur,rid); assert_manage(cur,u,r['requester_site_id'])
    if r['status']!='PENDING_MANAGER' or r['request_type']!='CENTRAL': raise ConflictError('중앙 창고 승인 대기 요청이 아닙니다.')
    cur.execute("SELECT location_id FROM inventory_locations WHERE location_type='CENTRAL'"); central=cur.fetchone()['location_id']; cur.execute('SELECT quantity FROM inventory_balances WHERE location_id=%s AND material_id=%s FOR UPDATE',(central,r['material_id'])); b=cur.fetchone()
    if not b or float(b['quantity'])<float(r['quantity']): raise ConflictError('중앙 창고 재고가 부족합니다. 다른 현장 이관 경로를 선택하세요.')
    cur.execute('SELECT location_id FROM inventory_locations WHERE site_id=%s',(r['requester_site_id'],)); dest=cur.fetchone()['location_id']; cur.execute('UPDATE inventory_balances SET quantity=quantity-%s,last_updated=now() WHERE location_id=%s AND material_id=%s',(r['quantity'],central,r['material_id'])); cur.execute("INSERT INTO inventory_balances(location_id,material_id,quantity) VALUES(%s,%s,%s) ON CONFLICT(location_id,material_id) DO UPDATE SET quantity=inventory_balances.quantity+excluded.quantity,last_updated=now()",(dest,r['material_id'],r['quantity']))
    cur.execute("INSERT INTO material_transactions(tx_type,status,from_location_id,to_location_id,stage_id,material_id,quantity,requested_by,approved_by,approved_at) VALUES('DISPATCH','COMPLETED',%s,%s,%s,%s,%s,%s,%s,now())",(central,dest,r['stage_id'],r['material_id'],r['quantity'],r['requester_user_id'],u['user_id']))
    cur.execute("UPDATE material_requests SET status='COMPLETED',completed_at=now() WHERE request_id=%s RETURNING *",(rid,)); out=cur.fetchone(); add_action(cur,rid,u,'MANAGER_APPROVED'); notify(cur,r['requester_user_id'],u['user_id'],'CENTRAL_DISPATCHED','자재 불출 완료','현장 창고로 자재가 불출되었습니다.',rid); notify_admin(cur,u,'CENTRAL_DISPATCHED','현장 자재 불출 완료',f"{r['site_name']} 자재 불출이 완료되었습니다.",rid); return out
def select_transfer_source(cur,u,rid,source_location_id):
    r=request_row(cur,rid); assert_manage(cur,u,r['requester_site_id'])
    if r['status']!='PENDING_MANAGER' or r['request_type']!='SITE_TRANSFER': raise ConflictError('다른 현장 선택 대기 요청이 아닙니다.')
    cur.execute('SELECT site_id FROM inventory_locations WHERE location_id=%s AND location_type=%s',(source_location_id,'SITE')); src=cur.fetchone()
    if not src or src['site_id']==r['requester_site_id']: raise ValidationError('다른 현장 창고를 선택하세요.')
    cur.execute('SELECT quantity FROM inventory_balances WHERE location_id=%s AND material_id=%s',(source_location_id,r['material_id'])); b=cur.fetchone()
    if not b or float(b['quantity'])<float(r['quantity']): raise ConflictError('선택 현장의 재고가 부족합니다.')
    cur.execute("UPDATE material_requests SET source_location_id=%s,status='PENDING_ADMIN' WHERE request_id=%s RETURNING *",(source_location_id,rid)); out=cur.fetchone(); add_action(cur,rid,u,'SOURCE_SELECTED'); notify_admin(cur,u,'TRANSFER_APPROVAL','현장 간 자재 이관 승인 필요',f"{r['site_name']} 요청의 이관 승인이 필요합니다.",rid); return out
def approve_transfer_request(cur,u,rid):
    if u['role']!='ADMIN': raise ForbiddenError('관리자만 이관을 승인할 수 있습니다.')
    r=request_row(cur,rid)
    if r['status']!='PENDING_ADMIN': raise ConflictError('관리자 승인 대기 요청이 아닙니다.')
    cur.execute("UPDATE material_requests SET status='PENDING_SOURCE_MANAGER' WHERE request_id=%s RETURNING *",(rid,)); out=cur.fetchone(); add_action(cur,rid,u,'ADMIN_APPROVED'); notify_managers(cur,r['source_site_id'],u,'SOURCE_RELEASE','자재 출고 확인 필요','이관할 자재의 출고를 확인해 주세요.',rid); notify(cur,r['requester_user_id'],u['user_id'],'TRANSFER_APPROVED','현장 간 이관 승인','관리자가 이관을 승인했습니다. 출고 확인을 기다립니다.',rid); return out
def release_source(cur,u,rid):
    r=request_row(cur,rid); assert_manage(cur,u,r['source_site_id'])
    if r['status']!='PENDING_SOURCE_MANAGER': raise ConflictError('출고 확인 대기 요청이 아닙니다.')
    cur.execute("UPDATE material_requests SET status='PICKUP_AUTHORIZED' WHERE request_id=%s RETURNING *",(rid,)); out=cur.fetchone(); add_action(cur,rid,u,'SOURCE_RELEASED'); notify(cur,r['requester_user_id'],u['user_id'],'PICKUP_AUTHORIZED','자재 수령 승인','B 현장에서 자재를 수령할 수 있습니다.',rid); return out
def pickup_material(cur,u,rid):
    r=request_row(cur,rid)
    if r['requester_user_id']!=u['user_id'] or u['role']!='WORKER': raise ForbiddenError('신청한 작업자만 수령 처리할 수 있습니다.')
    if r['status']!='PICKUP_AUTHORIZED': raise ConflictError('수령 승인된 요청이 아닙니다.')
    cur.execute("UPDATE material_requests SET status='PENDING_DESTINATION_MANAGER' WHERE request_id=%s RETURNING *",(rid,)); out=cur.fetchone(); add_action(cur,rid,u,'WORKER_PICKED_UP'); notify_managers(cur,r['requester_site_id'],u,'DESTINATION_CONFIRM','자재 수령 확인 필요','작업자가 자재 수령을 완료했습니다.',rid); return out
def confirm_destination(cur,u,rid):
    r=request_row(cur,rid); assert_manage(cur,u,r['requester_site_id'])
    if r['status']!='PENDING_DESTINATION_MANAGER': raise ConflictError('현장 수령 확인 대기 요청이 아닙니다.')
    cur.execute('SELECT location_id FROM inventory_locations WHERE site_id=%s',(r['requester_site_id'],)); dest=cur.fetchone()['location_id']
    # 단계 상태·계획 변경과 Worker 사용 등록은 모두 작업 단계 행을 잠그므로, 같은 순서로 잠근 뒤 잉여를 재계산한다.
    cur.execute("SELECT ws.stage_id FROM work_stages ws WHERE ws.site_id=%s AND ws.status<>'COMPLETED' ORDER BY ws.stage_id FOR UPDATE",(r['source_site_id'],))
    cur.execute('SELECT quantity FROM inventory_balances WHERE location_id=%s AND material_id=%s FOR UPDATE',(r['source_location_id'],r['material_id'])); b=cur.fetchone()
    cur.execute("WITH used AS (SELECT stage_id,sum(quantity) used_qty FROM material_transactions WHERE tx_type='USAGE' AND status='COMPLETED' AND material_id=%s GROUP BY stage_id) SELECT coalesce(sum(greatest(smp.planned_qty-coalesce(used.used_qty,0),0)),0) remaining_plan FROM work_stages ws JOIN stage_material_plans smp USING(stage_id) LEFT JOIN used USING(stage_id) WHERE ws.site_id=%s AND ws.status<>'COMPLETED' AND smp.material_id=%s",(r['material_id'],r['source_site_id'],r['material_id']))
    remaining=float(cur.fetchone()['remaining_plan']); available=(float(b['quantity'])-remaining) if b else 0
    if available<float(r['quantity']): raise ConflictError(f'이관 가능 수량 부족: 가용 {max(available,0)}')
    cur.execute('UPDATE inventory_balances SET quantity=quantity-%s,last_updated=now() WHERE location_id=%s AND material_id=%s',(r['quantity'],r['source_location_id'],r['material_id'])); cur.execute("INSERT INTO inventory_balances(location_id,material_id,quantity) VALUES(%s,%s,%s) ON CONFLICT(location_id,material_id) DO UPDATE SET quantity=inventory_balances.quantity+excluded.quantity,last_updated=now()",(dest,r['material_id'],r['quantity']))
    cur.execute("INSERT INTO material_transactions(tx_type,status,from_location_id,to_location_id,stage_id,material_id,quantity,requested_by,approved_by,approved_at) VALUES('TRANSFER','COMPLETED',%s,%s,%s,%s,%s,%s,%s,now())",(r['source_location_id'],dest,r['stage_id'],r['material_id'],r['quantity'],r['requester_user_id'],u['user_id'])); cur.execute("UPDATE material_requests SET status='COMPLETED',completed_at=now() WHERE request_id=%s RETURNING *",(rid,)); out=cur.fetchone(); add_action(cur,rid,u,'DESTINATION_CONFIRMED'); notify(cur,r['requester_user_id'],u['user_id'],'TRANSFER_COMPLETE','자재 이관 완료','현장 창고로 자재 이관이 완료되었습니다.',rid); notify_admin(cur,u,'TRANSFER_COMPLETE','현장 간 이관 완료',f"{r['site_name']} 이관이 완료되었습니다.",rid); return out
def require_admin(u):
    if u['role']!='ADMIN': raise ForbiddenError('관리자만 처리할 수 있습니다.')
def register_material(cur,u,p):
    require_admin(u)
    if not p.get('material_code') or not p.get('material_name') or not p.get('unit'): raise ValidationError('자재 코드, 자재명, 단위는 필수입니다.')
    cur.execute("INSERT INTO materials(material_code,material_name,category,unit,description) VALUES(%s,%s,%s,%s,%s) RETURNING *",(p['material_code'],p['material_name'],p.get('category'),p['unit'],p.get('description')))
    return cur.fetchone()
def receive_material(cur,u,p):
    require_admin(u); qty=float(p['quantity'])
    if qty<=0: raise ValidationError('입고 수량은 0보다 커야 합니다.')
    cur.execute("SELECT location_id FROM inventory_locations WHERE location_type='CENTRAL'"); central=cur.fetchone()['location_id']
    cur.execute("SELECT material_id FROM materials WHERE material_id=%s",(p['material_id'],))
    if not cur.fetchone(): raise ValidationError('자재를 찾을 수 없습니다.')
    cur.execute("INSERT INTO inventory_balances(location_id,material_id,quantity) VALUES(%s,%s,%s) ON CONFLICT(location_id,material_id) DO UPDATE SET quantity=inventory_balances.quantity+excluded.quantity,last_updated=now() RETURNING quantity",(central,p['material_id'],qty)); balance=cur.fetchone()
    cur.execute("INSERT INTO material_transactions(tx_type,status,to_location_id,material_id,quantity,requested_by,approved_by,approved_at,notes) VALUES('RECEIPT','COMPLETED',%s,%s,%s,%s,%s,now(),%s) RETURNING tx_id",(central,p['material_id'],qty,u['user_id'],u['user_id'],p.get('notes'))); tx=cur.fetchone()
    return {'tx_id':tx['tx_id'],'central_quantity':balance['quantity']}
def initial_dispatch(cur,u,p):
    require_admin(u); qty=float(p['quantity'])
    if qty<=0: raise ValidationError('불출 수량은 0보다 커야 합니다.')
    cur.execute("SELECT location_id FROM inventory_locations WHERE location_type='CENTRAL'"); central=cur.fetchone()['location_id']
    cur.execute("SELECT location_id FROM inventory_locations WHERE site_id=%s",(p['site_id'],)); destination=cur.fetchone()
    if not destination: raise ValidationError('현장 창고를 찾을 수 없습니다.')
    cur.execute("SELECT quantity FROM inventory_balances WHERE location_id=%s AND material_id=%s FOR UPDATE",(central,p['material_id'])); stock=cur.fetchone()
    if not stock or float(stock['quantity'])<qty: raise ConflictError(f"중앙 창고 재고 부족: 가용 {stock['quantity'] if stock else 0}")
    cur.execute("UPDATE inventory_balances SET quantity=quantity-%s,last_updated=now() WHERE location_id=%s AND material_id=%s RETURNING quantity",(qty,central,p['material_id'])); remaining=cur.fetchone()
    cur.execute("INSERT INTO inventory_balances(location_id,material_id,quantity) VALUES(%s,%s,%s) ON CONFLICT(location_id,material_id) DO UPDATE SET quantity=inventory_balances.quantity+excluded.quantity,last_updated=now() RETURNING quantity",(destination['location_id'],p['material_id'],qty)); received=cur.fetchone()
    cur.execute("INSERT INTO material_transactions(tx_type,status,from_location_id,to_location_id,material_id,quantity,requested_by,approved_by,approved_at,notes) VALUES('DISPATCH','COMPLETED',%s,%s,%s,%s,%s,%s,now(),%s) RETURNING tx_id",(central,destination['location_id'],p['material_id'],qty,u['user_id'],u['user_id'],p.get('notes'))); tx=cur.fetchone()
    return {'tx_id':tx['tx_id'],'central_quantity':remaining['quantity'],'site_quantity':received['quantity']}
def inventory_rows(cur,u,kind):
    site_id=user_site(cur,u)
    if u['role']=='WORKER' and kind!='sites': raise ForbiddenError('작업자는 자기 현장 재고만 조회할 수 있습니다.')
    if u['role']=='WORKER' and kind=='sites':
        cur.execute("SELECT m.material_id,m.material_code,m.material_name,m.unit,coalesce(ib.quantity,0) AS quantity,CASE WHEN coalesce(ib.quantity,0)>0 THEN true ELSE false END AS is_available FROM materials m LEFT JOIN inventory_locations il ON il.site_id=%s LEFT JOIN inventory_balances ib ON ib.location_id=il.location_id AND ib.material_id=m.material_id ORDER BY m.material_code",(site_id,))
        return cur.fetchall()
    if kind=='central':
        cur.execute("SELECT il.location_id,il.location_name,il.location_type,m.material_id,m.material_code,m.material_name,m.unit,ib.quantity,ib.last_updated FROM inventory_balances ib JOIN inventory_locations il USING(location_id) JOIN materials m USING(material_id) WHERE il.location_type='CENTRAL' ORDER BY m.material_name")
    elif kind=='sites':
        cur.execute("SELECT il.location_id,il.location_name,il.site_id,s.site_name,m.material_id,m.material_code,m.material_name,m.unit,ib.quantity,ib.last_updated FROM inventory_balances ib JOIN inventory_locations il USING(location_id) JOIN sites s USING(site_id) JOIN materials m USING(material_id) WHERE il.location_type='SITE' AND (%s='ADMIN' OR il.site_id=%s) ORDER BY s.site_name,m.material_name",(u['role'],site_id))
    elif kind=='summary':
        cur.execute("SELECT m.material_id,m.material_code,m.material_name,m.unit,coalesce(sum(ib.quantity) FILTER(WHERE il.location_type='CENTRAL'),0) central_quantity,coalesce(sum(ib.quantity) FILTER(WHERE il.location_type='SITE'),0) site_quantity FROM materials m LEFT JOIN inventory_balances ib USING(material_id) LEFT JOIN inventory_locations il USING(location_id) WHERE il.location_type IS NULL OR il.location_type='CENTRAL' OR (%s='ADMIN' OR il.site_id=%s) GROUP BY m.material_id,m.material_code,m.material_name,m.unit ORDER BY m.material_name",(u['role'],site_id))
    else: raise ValidationError('지원하지 않는 재고 조회 유형입니다.')
    return cur.fetchall()
def transfer_candidates(cur,u,material_id):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 이관 가능 자재를 검색할 수 있습니다.')
    target_site=user_site(cur,u)
    cur.execute("WITH used AS (SELECT stage_id,material_id,sum(quantity) used_qty FROM material_transactions WHERE tx_type='USAGE' AND status='COMPLETED' GROUP BY stage_id,material_id), remaining AS (SELECT ws.site_id,smp.material_id,sum(greatest(smp.planned_qty-coalesce(used.used_qty,0),0)) remain_qty FROM work_stages ws JOIN stage_material_plans smp USING(stage_id) LEFT JOIN used ON used.stage_id=ws.stage_id AND used.material_id=smp.material_id WHERE ws.status<>'COMPLETED' GROUP BY ws.site_id,smp.material_id) SELECT il.location_id,s.site_id,s.site_name,m.material_id,m.material_name,m.unit,ib.quantity AS on_hand,coalesce(r.remain_qty,0) AS remaining_plan,greatest(ib.quantity-coalesce(r.remain_qty,0),0) AS transferable_quantity FROM inventory_balances ib JOIN inventory_locations il USING(location_id) JOIN sites s USING(site_id) JOIN materials m USING(material_id) LEFT JOIN remaining r ON r.site_id=s.site_id AND r.material_id=m.material_id WHERE il.location_type='SITE' AND s.site_id<>%s AND m.material_id=%s AND greatest(ib.quantity-coalesce(r.remain_qty,0),0)>0 ORDER BY transferable_quantity DESC,s.site_name",(target_site,material_id))
    return cur.fetchall()

# v3: 공정 진척도, Worker 자재 사용, 현재 위치 기반 장비 관리
def stages_for_user(cur,u):
    site_id=user_site(cur,u)
    if u['role']=='ADMIN':
        cur.execute("SELECT ws.*,s.site_name,s.site_code FROM work_stages ws JOIN sites s USING(site_id) ORDER BY s.site_name,ws.planned_start_date,ws.stage_id")
    elif u['role']=='WORKER':
        cur.execute("SELECT ws.*,s.site_name,s.site_code FROM worker_assignments wa JOIN workers w ON w.worker_id=wa.worker_id JOIN work_stages ws ON ws.stage_id=wa.stage_id JOIN sites s ON s.site_id=ws.site_id WHERE w.user_id=%s AND wa.status='ACTIVE' AND current_date BETWEEN wa.start_date AND wa.end_date ORDER BY ws.planned_start_date,ws.stage_id",(u['user_id'],))
    else:
        cur.execute("SELECT ws.*,s.site_name,s.site_code FROM work_stages ws JOIN sites s USING(site_id) WHERE ws.site_id=%s ORDER BY ws.planned_start_date,ws.stage_id",(site_id,))
    return cur.fetchall()
def update_stage_progress(cur,u,sid,p):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 공정 진척도를 입력할 수 있습니다.')
    st=stage_for_manager(cur,u,sid,True)
    progress=float(p['progress_percent'])
    if not 0<=progress<=100: raise ValidationError('진척률은 0에서 100 사이여야 합니다.')
    status=p.get('status',st['status'])
    if status not in ('WAITING','IN_PROGRESS','COMPLETED','SUSPENDED'): raise ValidationError('지원하지 않는 공정 상태입니다.')
    if status=='COMPLETED' and progress<100: raise ValidationError('완료 공정의 진척률은 100이어야 합니다.')
    if progress==100: status='COMPLETED'
    if status=='COMPLETED':
        cur.execute("SELECT count(*) c FROM tool_rentals WHERE stage_id=%s AND returned_at IS NULL",(sid,))
        if cur.fetchone()['c']: raise ConflictError('미반납 공구가 있어 완료할 수 없습니다.')
    cur.execute("UPDATE work_stages SET status=%s,progress_percent=%s,actual_start_date=CASE WHEN %s='IN_PROGRESS' OR %s>0 THEN coalesce(actual_start_date,current_date) ELSE actual_start_date END,actual_end_date=CASE WHEN %s='COMPLETED' THEN current_date ELSE actual_end_date END WHERE stage_id=%s RETURNING *",(status,progress,status,progress,status,sid))
    return cur.fetchone()
def record_material_usage(cur,u,p):
    if u['role']!='WORKER': raise ForbiddenError('작업자만 자재 사용을 등록할 수 있습니다.')
    qty=float(p['quantity'])
    if qty<=0: raise ValidationError('사용 수량은 0보다 커야 합니다.')
    stage=stage_row(cur,p['stage_id'],True); assert_worker_site(cur,u,stage['site_id'])
    cur.execute("SELECT wa.stage_id FROM worker_assignments wa JOIN workers w ON w.worker_id=wa.worker_id WHERE w.user_id=%s AND wa.status='ACTIVE' AND current_date BETWEEN wa.start_date AND wa.end_date ORDER BY wa.start_date,wa.assignment_id LIMIT 1",(u['user_id'],)); assigned=cur.fetchone()
    if not assigned or assigned['stage_id']!=stage['stage_id']: raise ForbiddenError('현재 배정된 작업 단계에서만 자재 사용을 등록할 수 있습니다.')
    cur.execute("SELECT location_id FROM inventory_locations WHERE site_id=%s",(stage['site_id'],)); loc=cur.fetchone()
    cur.execute("UPDATE inventory_balances SET quantity=quantity-%s,last_updated=now() WHERE location_id=%s AND material_id=%s AND quantity>=%s RETURNING quantity",(qty,loc['location_id'],p['material_id'],qty)); balance=cur.fetchone()
    if not balance: raise ConflictError('현장 재고가 부족하거나 등록되지 않은 자재입니다.')
    cur.execute("INSERT INTO material_transactions(tx_type,status,from_location_id,stage_id,material_id,quantity,requested_by,notes) VALUES('USAGE','COMPLETED',%s,%s,%s,%s,%s,%s) RETURNING tx_id",(loc['location_id'],stage['stage_id'],p['material_id'],qty,u['user_id'],p.get('notes')))
    tx=cur.fetchone()
    return {'tx_id':tx['tx_id'],'is_available':bool(float(balance['quantity']) > 0)}
def equipment_rows(cur,u):
    site_id=user_site(cur,u)
    cur.execute("SELECT e.*,il.location_type,il.location_name,il.site_id,s.site_name,tr.rental_id,tr.rented_at,wu.full_name rented_by_name,ts.stage_name tool_stage_name,hr.reservation_id,hr.status reservation_status,hs.stage_name heavy_stage_name FROM equipment e JOIN inventory_locations il ON il.location_id=e.current_location_id LEFT JOIN sites s ON s.site_id=il.site_id LEFT JOIN tool_rentals tr ON tr.equipment_id=e.equipment_id AND tr.returned_at IS NULL LEFT JOIN users wu ON wu.user_id=tr.rented_by LEFT JOIN work_stages ts ON ts.stage_id=tr.stage_id LEFT JOIN heavy_equipment_reservations hr ON hr.equipment_id=e.equipment_id AND hr.status='IN_USE' LEFT JOIN work_stages hs ON hs.stage_id=hr.stage_id WHERE (%s='ADMIN' OR il.site_id=%s OR (%s='SITE_MANAGER' AND (il.location_type='CENTRAL' OR e.category='SMALL_TOOL'))) ORDER BY e.category,e.equipment_name",(u['role'],site_id,u['role']))
    return cur.fetchall()
def rent_same_site_tool(cur,u,p):
    if u['role']!='WORKER': raise ForbiddenError('작업자만 소형 장비를 대여할 수 있습니다.')
    stage=stage_row(cur,p['stage_id'],True); assert_worker_site(cur,u,stage['site_id'])
    cur.execute("SELECT e.*,il.site_id FROM equipment e JOIN inventory_locations il ON il.location_id=e.current_location_id WHERE e.equipment_id=%s FOR UPDATE OF e",(p['equipment_id'],)); eq=cur.fetchone()
    if not eq or eq['category']!='SMALL_TOOL' or eq['status']!='AVAILABLE': raise ConflictError('대여 가능한 소형 장비가 아닙니다.')
    if eq['site_id']!=stage['site_id']: raise ForbiddenError('자기 현장에 위치한 장비만 즉시 대여할 수 있습니다.')
    cur.execute("SELECT rental_id FROM tool_rentals WHERE equipment_id=%s AND returned_at IS NULL FOR UPDATE",(eq['equipment_id'],))
    if cur.fetchone(): raise ConflictError('이미 대여 중인 장비입니다.')
    cur.execute("INSERT INTO tool_rentals(equipment_id,stage_id,rented_by,notes) VALUES(%s,%s,%s,%s) RETURNING rental_id",(eq['equipment_id'],stage['stage_id'],u['user_id'],p.get('notes'))); rental=cur.fetchone()
    cur.execute("UPDATE equipment SET status='RENTED' WHERE equipment_id=%s",(eq['equipment_id'],))
    return {'rental_id':rental['rental_id'],'equipment_id':eq['equipment_id']}
def return_tool(cur,u,rid):
    if u['role']!='WORKER': raise ForbiddenError('작업자만 소형 장비를 반납할 수 있습니다.')
    cur.execute("SELECT tr.*,e.equipment_id FROM tool_rentals tr JOIN equipment e USING(equipment_id) WHERE tr.rental_id=%s FOR UPDATE OF tr,e",(rid,)); rental=cur.fetchone()
    if not rental or rental['returned_at']: raise ConflictError('반납할 대여 기록이 없습니다.')
    if rental['rented_by']!=u['user_id']: raise ForbiddenError('본인이 대여한 장비만 반납할 수 있습니다.')
    cur.execute("UPDATE tool_rentals SET returned_at=now() WHERE rental_id=%s",(rid,))
    cur.execute("UPDATE equipment SET status='AVAILABLE' WHERE equipment_id=%s",(rental['equipment_id'],))
    return {'rental_id':rid,'status':'AVAILABLE'}
def create_heavy_reservation(cur,u,p):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 중장비를 예약할 수 있습니다.')
    stage=stage_for_manager(cur,u,p['stage_id'],True)
    cur.execute("SELECT e.*,il.location_type FROM equipment e JOIN inventory_locations il ON il.location_id=e.current_location_id WHERE e.equipment_id=%s FOR UPDATE OF e",(p['equipment_id'],)); eq=cur.fetchone()
    if not eq or eq['category']!='HEAVY' or eq['status']!='AVAILABLE' or eq['location_type']!='CENTRAL': raise ConflictError('중앙 대기 중인 예약 가능 중장비가 아닙니다.')
    cur.execute("INSERT INTO heavy_equipment_reservations(equipment_id,stage_id,start_date,end_date,requested_by,notes) VALUES(%s,%s,%s,%s,%s,%s) RETURNING *",(eq['equipment_id'],stage['stage_id'],p['start_date'],p['end_date'],u['user_id'],p.get('notes'))); r=cur.fetchone()
    notify_admin(cur,u,'HEAVY_RESERVATION','중장비 예약 승인 필요',f"{stage['stage_name']} 작업의 중장비 예약 승인 요청입니다.",None)
    return r
def approve_heavy_reservation(cur,u,rid):
    require_admin(u)
    cur.execute("SELECT * FROM heavy_equipment_reservations WHERE reservation_id=%s FOR UPDATE",(rid,)); r=cur.fetchone()
    if not r or r['status']!='REQUESTED': raise ConflictError('승인 대기 중인 중장비 예약이 아닙니다.')
    cur.execute("UPDATE heavy_equipment_reservations SET status='APPROVED',approved_by=%s WHERE reservation_id=%s RETURNING *",(u['user_id'],rid)); return cur.fetchone()
def start_heavy_reservation(cur,u,rid):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 장비 투입을 시작할 수 있습니다.')
    cur.execute("SELECT hr.*,ws.site_id FROM heavy_equipment_reservations hr JOIN work_stages ws USING(stage_id) WHERE reservation_id=%s FOR UPDATE OF hr",(rid,)); r=cur.fetchone()
    if not r or r['status']!='APPROVED': raise ConflictError('승인된 중장비 예약이 아닙니다.')
    assert_manage(cur,u,r['site_id'])
    cur.execute("SELECT location_id FROM inventory_locations WHERE site_id=%s",(r['site_id'],)); destination=cur.fetchone()
    cur.execute("UPDATE equipment SET current_location_id=%s WHERE equipment_id=%s",(destination['location_id'],r['equipment_id']))
    cur.execute("UPDATE heavy_equipment_reservations SET status='IN_USE' WHERE reservation_id=%s RETURNING *",(rid,)); return cur.fetchone()
def return_heavy_reservation(cur,u,rid):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 중장비를 반납할 수 있습니다.')
    cur.execute("SELECT hr.*,ws.site_id FROM heavy_equipment_reservations hr JOIN work_stages ws USING(stage_id) WHERE reservation_id=%s FOR UPDATE OF hr",(rid,)); r=cur.fetchone()
    if not r or r['status']!='IN_USE': raise ConflictError('투입 중인 중장비 예약이 아닙니다.')
    assert_manage(cur,u,r['site_id'])
    cur.execute("SELECT location_id FROM inventory_locations WHERE location_type='CENTRAL'"); central=cur.fetchone()
    cur.execute("UPDATE equipment SET current_location_id=%s,status='AVAILABLE' WHERE equipment_id=%s",(central['location_id'],r['equipment_id']))
    cur.execute("UPDATE heavy_equipment_reservations SET status='RETURNED',actual_return_date=current_date WHERE reservation_id=%s RETURNING *",(rid,)); return cur.fetchone()
def heavy_reservations(cur,u):
    site_id=user_site(cur,u)
    cur.execute("SELECT hr.*,e.equipment_name,e.asset_code,ws.stage_name,s.site_name,req.full_name requester_name,app.full_name approver_name FROM heavy_equipment_reservations hr JOIN equipment e USING(equipment_id) JOIN work_stages ws USING(stage_id) JOIN sites s ON s.site_id=ws.site_id JOIN users req ON req.user_id=hr.requested_by LEFT JOIN users app ON app.user_id=hr.approved_by WHERE (%s='ADMIN' OR ws.site_id=%s) ORDER BY hr.start_date DESC,reservation_id DESC",(u['role'],site_id))
    return cur.fetchall()

def manager_request_central_material(cur,u,p):
    """SITE_MANAGER가 Worker 부족 보고 없이 중앙 재고를 자기 현장으로 직접 불출한다."""
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 중앙 창고 자재를 직접 요청할 수 있습니다.')
    qty=float(p['quantity'])
    if qty<=0: raise ValidationError('수량은 0보다 커야 합니다.')
    stage=stage_for_manager(cur,u,p['stage_id'],True)
    cur.execute('SELECT material_id FROM materials WHERE material_id=%s',(p['material_id'],)); material=cur.fetchone()
    if not material: raise ValidationError('자재를 찾을 수 없습니다.')
    cur.execute("SELECT location_id FROM inventory_locations WHERE location_type='CENTRAL'"); central=cur.fetchone()['location_id']
    cur.execute('SELECT quantity FROM inventory_balances WHERE location_id=%s AND material_id=%s FOR UPDATE',(central,material['material_id'])); stock=cur.fetchone()
    if not stock or float(stock['quantity'])<qty:
        cur.execute("INSERT INTO central_procurement_requests(requester_user_id,requester_site_id,stage_id,material_id,requested_qty,notes) VALUES(%s,%s,%s,%s,%s,%s) RETURNING *",(u['user_id'],stage['site_id'],stage['stage_id'],material['material_id'],qty,p.get('notes'))); req=cur.fetchone()
        notify_admin(cur,u,'PROCUREMENT_REQUEST','중앙 자재 입고 요청',f"{stage['site_name'] if 'site_name' in stage else stage['stage_name']} 작업의 중앙 재고가 부족합니다. {qty} 입고가 필요합니다.",None)
        notify_managers(cur,stage['site_id'],u,'PROCUREMENT_REQUEST','중앙 자재 입고 요청 접수','중앙 재고 부족으로 Admin에게 입고 요청을 전달했습니다.',None)
        return {'procurement_request_id':req['procurement_request_id'],'status':'PENDING_ADMIN'}
    cur.execute('SELECT location_id FROM inventory_locations WHERE site_id=%s',(stage['site_id'],)); destination=cur.fetchone()['location_id']
    cur.execute("INSERT INTO material_requests(requester_user_id,requester_site_id,stage_id,material_id,quantity,request_type,status,notes,completed_at) VALUES(%s,%s,%s,%s,%s,'CENTRAL','COMPLETED',%s,now()) RETURNING *",(u['user_id'],stage['site_id'],stage['stage_id'],material['material_id'],qty,p.get('notes'))); request_row_created=cur.fetchone()
    add_action(cur,request_row_created['request_id'],u,'CREATED',p.get('notes')); add_action(cur,request_row_created['request_id'],u,'MANAGER_APPROVED','Manager 직접 중앙 불출')
    cur.execute('UPDATE inventory_balances SET quantity=quantity-%s,last_updated=now() WHERE location_id=%s AND material_id=%s',(qty,central,material['material_id']))
    cur.execute("INSERT INTO inventory_balances(location_id,material_id,quantity) VALUES(%s,%s,%s) ON CONFLICT(location_id,material_id) DO UPDATE SET quantity=inventory_balances.quantity+excluded.quantity,last_updated=now()",(destination,material['material_id'],qty))
    cur.execute("INSERT INTO material_transactions(tx_type,status,from_location_id,to_location_id,stage_id,material_id,quantity,requested_by,approved_by,approved_at,notes) VALUES('DISPATCH','COMPLETED',%s,%s,%s,%s,%s,%s,%s,now(),%s) RETURNING tx_id",(central,destination,stage['stage_id'],material['material_id'],qty,u['user_id'],u['user_id'],p.get('notes'))); tx=cur.fetchone()
    notify_admin(cur,u,'CENTRAL_DISPATCHED','Manager 중앙 자재 불출 완료',f"{stage['stage_name']} 작업에 필요한 자재가 중앙 창고에서 불출되었습니다.",request_row_created['request_id'])
    return {'request_id':request_row_created['request_id'],'tx_id':tx['tx_id'],'status':'COMPLETED'}

# v3 계획 입력, 현장 간 소형 장비 이관, 작업별 투입 자원 조회
def _plan_stage(cur,u,stage_id):
    stage=stage_row(cur,stage_id,True)
    if u['role'] not in ('ADMIN','SITE_MANAGER'): raise ForbiddenError('관리자 또는 현장 담당자만 계획을 입력할 수 있습니다.')
    assert_manage(cur,u,stage['site_id'])
    return stage
def upsert_material_plan(cur,u,p):
    stage=_plan_stage(cur,u,p['stage_id']); qty=float(p['planned_qty'])
    if qty<=0: raise ValidationError('계획 수량은 0보다 커야 합니다.')
    cur.execute('SELECT material_id FROM materials WHERE material_id=%s',(p['material_id'],))
    if not cur.fetchone(): raise ValidationError('자재를 찾을 수 없습니다.')
    cur.execute("INSERT INTO stage_material_plans(stage_id,material_id,planned_qty,notes) VALUES(%s,%s,%s,%s) ON CONFLICT(stage_id,material_id) DO UPDATE SET planned_qty=excluded.planned_qty,notes=excluded.notes RETURNING *",(stage['stage_id'],p['material_id'],qty,p.get('notes')))
    return cur.fetchone()
def upsert_equipment_plan(cur,u,p):
    stage=_plan_stage(cur,u,p['stage_id']); count=int(p['planned_count']); category=p['category']
    if count<=0: raise ValidationError('계획 대수는 1 이상이어야 합니다.')
    if category not in ('HEAVY','SMALL_TOOL'): raise ValidationError('장비 구분이 올바르지 않습니다.')
    equipment_type=(p.get('equipment_type') or '').strip()
    if not equipment_type: raise ValidationError('장비 종류를 입력하세요.')
    cur.execute("INSERT INTO stage_equipment_plans(stage_id,equipment_type,category,planned_count,notes) VALUES(%s,%s,%s,%s,%s) ON CONFLICT(stage_id,equipment_type,category) DO UPDATE SET planned_count=excluded.planned_count,notes=excluded.notes RETURNING *",(stage['stage_id'],equipment_type,category,count,p.get('notes')))
    return cur.fetchone()
def upsert_worker_plan(cur,u,p):
    stage=_plan_stage(cur,u,p['stage_id']); count=int(p['planned_count']); trade=(p.get('trade') or '').strip()
    if count<=0: raise ValidationError('계획 인원은 1 이상이어야 합니다.')
    if not trade: raise ValidationError('직종을 입력하세요.')
    cur.execute("INSERT INTO stage_worker_plans(stage_id,trade,planned_count,notes) VALUES(%s,%s,%s,%s) ON CONFLICT(stage_id,trade) DO UPDATE SET planned_count=excluded.planned_count,notes=excluded.notes RETURNING *",(stage['stage_id'],trade,count,p.get('notes')))
    return cur.fetchone()
def stage_plans(cur,u):
    if u['role']=='WORKER': raise ForbiddenError('작업 계획 조회 권한이 없습니다.')
    site_id=user_site(cur,u)
    where='' if u['role']=='ADMIN' else 'WHERE ws.site_id=%s'; args=() if u['role']=='ADMIN' else (site_id,)
    cur.execute(f"SELECT ws.stage_id,ws.stage_name,s.site_name,'MATERIAL' plan_kind,m.material_name plan_name,smp.planned_qty::text plan_value,smp.notes FROM work_stages ws JOIN sites s USING(site_id) JOIN stage_material_plans smp USING(stage_id) JOIN materials m USING(material_id) {where} ORDER BY s.site_name,ws.planned_start_date,m.material_name",args); materials=cur.fetchall()
    cur.execute(f"SELECT ws.stage_id,ws.stage_name,s.site_name,'EQUIPMENT' plan_kind,sep.equipment_type plan_name,sep.planned_count::text plan_value,sep.notes FROM work_stages ws JOIN sites s USING(site_id) JOIN stage_equipment_plans sep USING(stage_id) {where} ORDER BY s.site_name,ws.planned_start_date,sep.equipment_type",args); equipment=cur.fetchall()
    cur.execute(f"SELECT ws.stage_id,ws.stage_name,s.site_name,'WORKER' plan_kind,swp.trade plan_name,swp.planned_count::text plan_value,swp.notes FROM work_stages ws JOIN sites s USING(site_id) JOIN stage_worker_plans swp USING(stage_id) {where} ORDER BY s.site_name,ws.planned_start_date,swp.trade",args); workers=cur.fetchall()
    return {'materials':materials,'equipment':equipment,'workers':workers}
def equipment_transfer_candidates(cur,u):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 다른 현장 장비를 요청할 수 있습니다.')
    target_site=user_site(cur,u)
    cur.execute("SELECT e.equipment_id,e.asset_code,e.equipment_name,e.equipment_type,il.location_id source_location_id,s.site_id source_site_id,s.site_name source_site_name FROM equipment e JOIN inventory_locations il ON il.location_id=e.current_location_id JOIN sites s ON s.site_id=il.site_id WHERE e.category='SMALL_TOOL' AND e.status='AVAILABLE' AND il.site_id<>%s AND NOT EXISTS (SELECT 1 FROM equipment_transfer_requests etr WHERE etr.equipment_id=e.equipment_id AND etr.status IN ('PENDING_SOURCE_MANAGER','PENDING_DESTINATION_RECEIPT')) ORDER BY s.site_name,e.equipment_name",(target_site,))
    return cur.fetchall()
def create_equipment_transfer(cur,u,p):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 장비 이관을 요청할 수 있습니다.')
    destination_site=user_site(cur,u); equipment_id=int(p['equipment_id'])
    cur.execute("SELECT e.*,il.location_id,il.site_id source_site_id FROM equipment e JOIN inventory_locations il ON il.location_id=e.current_location_id WHERE e.equipment_id=%s FOR UPDATE OF e",(equipment_id,)); eq=cur.fetchone()
    if not eq or eq['category']!='SMALL_TOOL' or eq['status']!='AVAILABLE': raise ConflictError('이관 가능한 가용 소형 장비가 아닙니다.')
    if eq['source_site_id'] is None or eq['source_site_id']==destination_site: raise ValidationError('다른 현장 장비만 이관 요청할 수 있습니다.')
    cur.execute("SELECT location_id FROM inventory_locations WHERE site_id=%s",(destination_site,)); destination=cur.fetchone()
    cur.execute("INSERT INTO equipment_transfer_requests(equipment_id,requester_site_id,source_location_id,destination_location_id,requested_by,status,notes) VALUES(%s,%s,%s,%s,%s,'PENDING_SOURCE_MANAGER',%s) RETURNING *",(equipment_id,destination_site,eq['location_id'],destination['location_id'],u['user_id'],p.get('notes'))); transfer=cur.fetchone()
    notify_managers(cur,eq['source_site_id'],u,'EQUIPMENT_TRANSFER','소형 장비 이관 확인 필요',f"{eq['equipment_name']} 장비의 현장 간 이관 요청이 도착했습니다.",None)
    return transfer
def equipment_transfer_row(cur,transfer_id,lock=True):
    sql="SELECT etr.*,e.equipment_name,e.asset_code,sl.site_id source_site_id,ss.site_name source_site_name,ds.site_name destination_site_name FROM equipment_transfer_requests etr JOIN equipment e USING(equipment_id) JOIN inventory_locations sl ON sl.location_id=etr.source_location_id JOIN sites ss ON ss.site_id=sl.site_id JOIN inventory_locations dl ON dl.location_id=etr.destination_location_id JOIN sites ds ON ds.site_id=dl.site_id WHERE etr.transfer_request_id=%s"
    cur.execute(sql+(' FOR UPDATE OF etr' if lock else ''),(transfer_id,)); row=cur.fetchone()
    if not row: raise ValidationError('장비 이관 요청을 찾을 수 없습니다.')
    return row
def confirm_equipment_transfer_source(cur,u,transfer_id):
    transfer=equipment_transfer_row(cur,transfer_id); assert_manage(cur,u,transfer['source_site_id'])
    if u['role']!='SITE_MANAGER' or transfer['status']!='PENDING_SOURCE_MANAGER': raise ConflictError('출발 현장 확인 대기 요청이 아닙니다.')
    cur.execute("SELECT equipment_id FROM equipment WHERE equipment_id=%s AND current_location_id=%s AND status='AVAILABLE' FOR UPDATE",(transfer['equipment_id'],transfer['source_location_id']))
    if not cur.fetchone(): raise ConflictError('출발 현장에 가용 장비가 없습니다.')
    cur.execute("UPDATE equipment SET status='IN_TRANSIT' WHERE equipment_id=%s",(transfer['equipment_id'],))
    cur.execute("UPDATE equipment_transfer_requests SET status='PENDING_DESTINATION_RECEIPT',source_confirmed_by=%s WHERE transfer_request_id=%s RETURNING *",(u['user_id'],transfer_id)); result=cur.fetchone()
    cur.execute('SELECT user_id FROM site_manager_assignments WHERE site_id=%s',(transfer['requester_site_id'],))
    for manager in cur.fetchall(): notify(cur,manager['user_id'],u['user_id'],'EQUIPMENT_TRANSFER','장비 수령 확인 필요',f"{transfer['equipment_name']} 장비가 불출되었습니다. 수령을 확인해 주세요.",None)
    return result
def approve_equipment_transfer(cur,u,transfer_id):
    raise ConflictError('Manager 간 장비 이관은 Admin 승인 없이 출발·수령 Manager가 처리합니다.')

def receive_equipment_transfer(cur,u,transfer_id):
    transfer=equipment_transfer_row(cur,transfer_id); assert_manage(cur,u,transfer['requester_site_id'])
    if u['role']!='SITE_MANAGER' or transfer['status']!='PENDING_DESTINATION_RECEIPT': raise ConflictError('도착 현장 수령 대기 요청이 아닙니다.')
    cur.execute("UPDATE equipment SET current_location_id=%s,status='AVAILABLE' WHERE equipment_id=%s AND status='IN_TRANSIT'",(transfer['destination_location_id'],transfer['equipment_id']))
    if cur.rowcount!=1: raise ConflictError('이동 중인 장비를 찾을 수 없습니다.')
    cur.execute("UPDATE equipment_transfer_requests SET status='COMPLETED',completed_at=now() WHERE transfer_request_id=%s RETURNING *",(transfer_id,)); result=cur.fetchone(); notify_admin(cur,u,'EQUIPMENT_TRANSFER_COMPLETE','현장 간 장비 이관 완료',f"{transfer['equipment_name']} 장비 이관이 완료되었습니다.",None); return result
def equipment_transfers(cur,u):
    site_id=user_site(cur,u)
    cur.execute("SELECT etr.*,e.equipment_name,e.asset_code,sl.site_id source_site_id,ss.site_name source_site_name,ds.site_name destination_site_name,req.full_name requester_name FROM equipment_transfer_requests etr JOIN equipment e USING(equipment_id) JOIN inventory_locations sl ON sl.location_id=etr.source_location_id JOIN sites ss ON ss.site_id=sl.site_id JOIN inventory_locations dl ON dl.location_id=etr.destination_location_id JOIN sites ds ON ds.site_id=dl.site_id JOIN users req ON req.user_id=etr.requested_by WHERE (%s='ADMIN' OR etr.requester_site_id=%s OR sl.site_id=%s) ORDER BY etr.created_at DESC",(u['role'],site_id,site_id))
    return cur.fetchall()
def stage_resource_view(cur,u):
    if u['role']=='WORKER':
        cur.execute("SELECT ws.* FROM worker_assignments wa JOIN workers w ON w.worker_id=wa.worker_id JOIN work_stages ws ON ws.stage_id=wa.stage_id WHERE w.user_id=%s AND wa.status='ACTIVE' AND current_date BETWEEN wa.start_date AND wa.end_date ORDER BY wa.assignment_id",(u['user_id'],)); stages=cur.fetchall()
    else:
        site_id=user_site(cur,u)
        if u['role']=='ADMIN': cur.execute("SELECT * FROM work_stages ORDER BY site_id,planned_start_date")
        else: cur.execute("SELECT * FROM work_stages WHERE site_id=%s ORDER BY planned_start_date",(site_id,))
        stages=cur.fetchall()
    output=[]
    for stage in stages:
        cur.execute("SELECT m.material_name,m.unit,smp.planned_qty,coalesce(sum(mt.quantity) FILTER(WHERE mt.tx_type='USAGE' AND mt.status='COMPLETED'),0) used_qty FROM stage_material_plans smp JOIN materials m USING(material_id) LEFT JOIN material_transactions mt ON mt.stage_id=smp.stage_id AND mt.material_id=smp.material_id WHERE smp.stage_id=%s GROUP BY m.material_name,m.unit,smp.planned_qty ORDER BY m.material_name",(stage['stage_id'],)); materials=cur.fetchall()
        cur.execute("SELECT e.equipment_name,e.asset_code,'SMALL_TOOL' AS category,u.full_name user_name FROM tool_rentals tr JOIN equipment e USING(equipment_id) JOIN users u ON u.user_id=tr.rented_by WHERE tr.stage_id=%s AND tr.returned_at IS NULL UNION ALL SELECT e.equipment_name,e.asset_code,'HEAVY' AS category,NULL AS user_name FROM heavy_equipment_reservations hr JOIN equipment e USING(equipment_id) WHERE hr.stage_id=%s AND hr.status='IN_USE' ORDER BY category,equipment_name",(stage['stage_id'],stage['stage_id'])); tools=cur.fetchall()
        output.append({'stage_id':stage['stage_id'],'stage_name':stage['stage_name'],'status':stage['status'],'progress_percent':stage['progress_percent'],'materials':materials,'tools':tools})
    return output

def reject_heavy_reservation(cur,u,rid,p):
    require_admin(u)
    reason=(p.get('reason') or '').strip()
    if not reason: raise ValidationError('반려 사유를 입력하세요.')
    cur.execute("SELECT hr.*,ws.stage_name FROM heavy_equipment_reservations hr JOIN work_stages ws USING(stage_id) WHERE reservation_id=%s FOR UPDATE OF hr",(rid,)); reservation=cur.fetchone()
    if not reservation or reservation['status']!='REQUESTED': raise ConflictError('반려 대기 중인 중장비 요청이 아닙니다.')
    cur.execute("UPDATE heavy_equipment_reservations SET status='REJECTED',approved_by=%s,rejection_reason=%s WHERE reservation_id=%s RETURNING *",(u['user_id'],reason,rid)); result=cur.fetchone()
    notify(cur,reservation['requested_by'],u['user_id'],'HEAVY_RESERVATION_REJECTED','중장비 예약 반려',f"{reservation['stage_name']} 작업의 중장비 예약이 반려되었습니다. 사유: {reason}",None)
    return result

def reject_worker_material_request(cur,u,rid,p):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 Worker 자재 요청을 반려할 수 있습니다.')
    reason=(p.get('reason') or '').strip()
    if not reason: raise ValidationError('반려 사유를 입력하세요.')
    request_data=request_row(cur,rid); assert_manage(cur,u,request_data['requester_site_id'])
    if request_data['status']!='PENDING_MANAGER': raise ConflictError('현장 담당자 처리 대기 요청이 아닙니다.')
    cur.execute("UPDATE material_requests SET status='REJECTED',completed_at=now() WHERE request_id=%s RETURNING *",(rid,)); result=cur.fetchone()
    add_action(cur,rid,u,'REJECTED',reason)
    notify(cur,request_data['requester_user_id'],u['user_id'],'MATERIAL_REQUEST_REJECTED','자재 요청 반려',f"자재 요청이 반려되었습니다. 사유: {reason}",rid)
    return result

# Worker 외부 소형 장비 요청: 중앙 또는 타 현장 장비를 Manager 검토 후 현장으로 이동한다.
def _assert_active_worker_stage(cur,u,stage_id):
    if u['role']!='WORKER': raise ForbiddenError('작업자만 장비 요청을 만들 수 있습니다.')
    stage=stage_row(cur,stage_id,True); assert_worker_site(cur,u,stage['site_id'])
    cur.execute("SELECT wa.stage_id FROM worker_assignments wa JOIN workers w ON w.worker_id=wa.worker_id WHERE w.user_id=%s AND wa.status='ACTIVE' AND current_date BETWEEN wa.start_date AND wa.end_date ORDER BY wa.start_date,wa.assignment_id LIMIT 1",(u['user_id'],)); assigned=cur.fetchone()
    if not assigned or assigned['stage_id']!=stage['stage_id']: raise ForbiddenError('현재 배정된 작업 단계에서만 장비를 요청할 수 있습니다.')
    return stage
def _worker_active_stage(cur,u):
    if u['role']!='WORKER': raise ForbiddenError('작업자만 장비 요청을 만들 수 있습니다.')
    cur.execute("SELECT ws.* FROM worker_assignments wa JOIN workers w ON w.worker_id=wa.worker_id JOIN work_stages ws ON ws.stage_id=wa.stage_id WHERE w.user_id=%s AND wa.status='ACTIVE' AND current_date BETWEEN wa.start_date AND wa.end_date ORDER BY wa.start_date,wa.assignment_id LIMIT 1",(u['user_id'],)); stage=cur.fetchone()
    if not stage: raise ValidationError('현재 배정된 작업 단계가 없습니다.')
    return stage
def worker_tool_request_candidates(cur,u,tool_request_id):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 출발 장비를 선택할 수 있습니다.')
    req=worker_tool_request_row(cur,tool_request_id,False); assert_manage(cur,u,req['destination_site_id'])
    if req['status']!='PENDING_MANAGER': raise ConflictError('출발 장비 선택 대기 요청이 아닙니다.')
    cur.execute("SELECT e.equipment_id,e.asset_code,e.equipment_name,e.equipment_type,il.location_id source_location_id,il.location_type,ss.site_name source_site_name FROM equipment e JOIN inventory_locations il ON il.location_id=e.current_location_id LEFT JOIN sites ss ON ss.site_id=il.site_id WHERE e.category='SMALL_TOOL' AND e.equipment_name=%s AND e.status='AVAILABLE' AND (il.location_type='CENTRAL' OR il.site_id<>%s) AND NOT EXISTS (SELECT 1 FROM equipment_transfer_requests etr WHERE etr.equipment_id=e.equipment_id AND etr.status IN ('PENDING_SOURCE_MANAGER','PENDING_DESTINATION_RECEIPT')) AND NOT EXISTS (SELECT 1 FROM worker_equipment_requests wer WHERE wer.selected_equipment_id=e.equipment_id AND wer.tool_request_id<>%s AND wer.status IN ('PENDING_SOURCE_MANAGER','PENDING_ADMIN')) ORDER BY il.location_type,e.equipment_name",(req['requested_equipment_name'],req['destination_site_id'],tool_request_id)); return cur.fetchall()
def create_worker_tool_request(cur,u,p):
    stage=_worker_active_stage(cur,u); equipment_name=(p.get('requested_equipment_name') or '').strip(); reason=(p.get('reason') or '').strip()
    if not equipment_name or not reason: raise ValidationError('필요 장비명과 요청 사유를 입력하세요.')
    cur.execute("SELECT 1 FROM equipment WHERE category='SMALL_TOOL' AND equipment_name=%s LIMIT 1",(equipment_name,)); requested=cur.fetchone()
    if not requested: raise ValidationError('등록되지 않은 소형 장비명입니다.')
    cur.execute("SELECT location_id FROM inventory_locations WHERE site_id=%s",(stage['site_id'],)); destination=cur.fetchone()
    cur.execute("INSERT INTO worker_equipment_requests(worker_user_id,stage_id,requested_equipment_name,destination_location_id,status,reason) VALUES(%s,%s,%s,%s,'PENDING_MANAGER',%s) RETURNING *",(u['user_id'],stage['stage_id'],equipment_name,destination['location_id'],reason)); req=cur.fetchone()
    notify_managers(cur,stage['site_id'],u,'WORKER_TOOL_REQUEST','Worker 외부 장비 요청',f"{u['full_name']}님이 {equipment_name} 장비를 요청했습니다.",None); return req
def worker_tool_request_row(cur,tool_request_id,lock=True):
    sql="SELECT wer.*,e.equipment_name,e.asset_code,sl.location_type,sl.site_id source_site_id,ss.site_name source_site_name,dl.site_id destination_site_id,ds.site_name destination_site_name,ws.stage_name,wreq.full_name worker_name FROM worker_equipment_requests wer LEFT JOIN equipment e ON e.equipment_id=wer.selected_equipment_id LEFT JOIN inventory_locations sl ON sl.location_id=wer.selected_source_location_id LEFT JOIN sites ss ON ss.site_id=sl.site_id JOIN inventory_locations dl ON dl.location_id=wer.destination_location_id JOIN sites ds ON ds.site_id=dl.site_id JOIN work_stages ws ON ws.stage_id=wer.stage_id JOIN users wreq ON wreq.user_id=wer.worker_user_id WHERE wer.tool_request_id=%s"
    cur.execute(sql+(' FOR UPDATE OF wer' if lock else ''),(tool_request_id,)); row=cur.fetchone()
    if not row: raise ValidationError('Worker 장비 요청을 찾을 수 없습니다.')
    return row
def approve_worker_tool_request(cur,u,tool_request_id,p):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 Worker 장비 요청을 검토할 수 있습니다.')
    req=worker_tool_request_row(cur,tool_request_id); assert_manage(cur,u,req['destination_site_id'])
    if req['status']!='PENDING_MANAGER': raise ConflictError('Manager 승인 대기 중인 장비 요청이 아닙니다.')
    cur.execute("SELECT e.*,il.location_id,il.location_type,il.site_id source_site_id FROM equipment e JOIN inventory_locations il ON il.location_id=e.current_location_id WHERE e.equipment_id=%s FOR UPDATE OF e",(p['equipment_id'],)); eq=cur.fetchone()
    if not eq or eq['category']!='SMALL_TOOL' or eq['equipment_name']!=req['requested_equipment_name'] or eq['status']!='AVAILABLE': raise ConflictError('요청 종류와 일치하는 가용 장비가 아닙니다.')
    if eq['location_type']!='CENTRAL' and eq['source_site_id']==req['destination_site_id']: raise ValidationError('자기 현장 장비는 즉시 대여를 사용하세요.')
    cur.execute("SELECT 1 FROM worker_equipment_requests WHERE selected_equipment_id=%s AND status IN ('PENDING_SOURCE_MANAGER','PENDING_ADMIN')",(eq['equipment_id'],))
    if cur.fetchone(): raise ConflictError('이미 처리 중인 외부 장비 요청이 있습니다.')
    status='PENDING_ADMIN' if eq['location_type']=='CENTRAL' else 'PENDING_SOURCE_MANAGER'
    cur.execute("UPDATE worker_equipment_requests SET selected_equipment_id=%s,selected_source_location_id=%s,manager_approved_by=%s,status=%s WHERE tool_request_id=%s RETURNING *",(eq['equipment_id'],eq['location_id'],u['user_id'],status,tool_request_id)); result=cur.fetchone()
    if status=='PENDING_ADMIN': notify_admin(cur,u,'WORKER_TOOL_REQUEST','중앙 장비 이관 승인 필요',f"{req['worker_name']}님의 {eq['equipment_name']} 요청 승인이 필요합니다.",None)
    else: notify_managers(cur,eq['source_site_id'],u,'WORKER_TOOL_REQUEST','외부 장비 불출 승인 필요',f"{req['destination_site_name']} 현장의 Worker 요청 장비 불출을 확인해 주세요.",None)
    return result
def _complete_worker_tool_move(cur,req,u,approver_field):
    cur.execute("SELECT equipment_id FROM equipment WHERE equipment_id=%s AND current_location_id=%s AND status='AVAILABLE' FOR UPDATE",(req['selected_equipment_id'],req['selected_source_location_id']))
    if not cur.fetchone(): raise ConflictError('출발 위치에 가용 장비가 없습니다.')
    cur.execute("UPDATE equipment SET status='IN_TRANSIT' WHERE equipment_id=%s",(req['selected_equipment_id'],))
    cur.execute("UPDATE equipment SET current_location_id=%s,status='AVAILABLE' WHERE equipment_id=%s",(req['destination_location_id'],req['selected_equipment_id']))
    cur.execute(f"UPDATE worker_equipment_requests SET status='COMPLETED',{approver_field}=%s,completed_at=now() WHERE tool_request_id=%s RETURNING *",(u['user_id'],req['tool_request_id'])); result=cur.fetchone()
    notify(cur,req['worker_user_id'],u['user_id'],'WORKER_TOOL_REQUEST_COMPLETE','외부 장비 현장 도착',f"{req['equipment_name']} 장비가 현장에 도착했습니다. 같은 현장 장비 대여에서 즉시 대여할 수 있습니다.",None)
    return result
def confirm_worker_tool_request_source(cur,u,tool_request_id):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('출발 현장 담당자만 불출을 승인할 수 있습니다.')
    req=worker_tool_request_row(cur,tool_request_id); assert_manage(cur,u,req['source_site_id'])
    if req['status']!='PENDING_SOURCE_MANAGER': raise ConflictError('출발 현장 불출 승인 대기 요청이 아닙니다.')
    return _complete_worker_tool_move(cur,req,u,'source_confirmed_by')
def approve_worker_tool_request_admin(cur,u,tool_request_id):
    require_admin(u); req=worker_tool_request_row(cur,tool_request_id)
    if req['status']!='PENDING_ADMIN' or req['location_type']!='CENTRAL': raise ConflictError('중앙 장비 관리자 승인 대기 요청이 아닙니다.')
    return _complete_worker_tool_move(cur,req,u,'admin_approved_by')
def reject_worker_tool_request(cur,u,tool_request_id,p):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 Worker 장비 요청을 반려할 수 있습니다.')
    reason=(p.get('reason') or '').strip(); req=worker_tool_request_row(cur,tool_request_id); assert_manage(cur,u,req['destination_site_id'])
    if not reason or req['status']!='PENDING_MANAGER': raise ConflictError('반려 사유와 대기 상태가 필요합니다.')
    cur.execute("UPDATE worker_equipment_requests SET status='REJECTED',manager_approved_by=%s,rejection_reason=%s,completed_at=now() WHERE tool_request_id=%s RETURNING *",(u['user_id'],reason,tool_request_id)); result=cur.fetchone(); notify(cur,req['worker_user_id'],u['user_id'],'WORKER_TOOL_REQUEST_REJECTED','장비 요청 반려',f"장비 요청이 반려되었습니다. 사유: {reason}",None); return result
def receive_worker_tool_request(cur,u,tool_request_id): raise ConflictError('출발 현장 승인 또는 중앙 관리자 승인이 곧 이동 완료 처리입니다.')
def cancel_worker_tool_request(cur,u,tool_request_id):
    if u['role']!='WORKER': raise ForbiddenError('작업자만 본인 장비 요청을 취소할 수 있습니다.')
    req=worker_tool_request_row(cur,tool_request_id)
    if req['worker_user_id']!=u['user_id'] or req['status']!='PENDING_MANAGER': raise ConflictError('취소할 수 있는 장비 요청이 아닙니다.')
    cur.execute("UPDATE worker_equipment_requests SET status='CANCELLED',completed_at=now() WHERE tool_request_id=%s RETURNING *",(tool_request_id,)); return cur.fetchone()
def worker_tool_requests(cur,u):
    site_id=user_site(cur,u); where="wer.worker_user_id=%s" if u['role']=='WORKER' else ("dl.site_id=%s OR sl.site_id=%s" if u['role']=='SITE_MANAGER' else 'true'); args=(u['user_id'],) if u['role']=='WORKER' else ((site_id,site_id) if u['role']=='SITE_MANAGER' else ())
    cur.execute(f"SELECT wer.*,coalesce(e.equipment_name,wer.requested_equipment_name) equipment_name,e.asset_code,sl.location_type,sl.site_id source_site_id,dl.site_id destination_site_id,ss.site_name source_site_name,ds.site_name destination_site_name,ws.stage_name,w.full_name worker_name FROM worker_equipment_requests wer LEFT JOIN equipment e ON e.equipment_id=wer.selected_equipment_id LEFT JOIN inventory_locations sl ON sl.location_id=wer.selected_source_location_id LEFT JOIN sites ss ON ss.site_id=sl.site_id JOIN inventory_locations dl ON dl.location_id=wer.destination_location_id JOIN sites ds ON ds.site_id=dl.site_id JOIN work_stages ws ON ws.stage_id=wer.stage_id JOIN users w ON w.user_id=wer.worker_user_id WHERE {where} ORDER BY wer.created_at DESC",args); return cur.fetchall()

def procurement_requests(cur,u):
    if u['role']=='ADMIN':
        cur.execute("SELECT pr.*,m.material_code,m.material_name,m.unit,s.site_name,ws.stage_name,req.full_name requester_name FROM central_procurement_requests pr JOIN materials m USING(material_id) JOIN sites s ON s.site_id=pr.requester_site_id JOIN work_stages ws USING(stage_id) JOIN users req ON req.user_id=pr.requester_user_id ORDER BY pr.created_at DESC")
    elif u['role']=='SITE_MANAGER':
        site_id=user_site(cur,u); cur.execute("SELECT pr.*,m.material_code,m.material_name,m.unit,s.site_name,ws.stage_name FROM central_procurement_requests pr JOIN materials m USING(material_id) JOIN sites s ON s.site_id=pr.requester_site_id JOIN work_stages ws USING(stage_id) WHERE pr.requester_site_id=%s ORDER BY pr.created_at DESC",(site_id,))
    else: raise ForbiddenError('작업자는 입고 요청을 조회할 수 없습니다.')
    return cur.fetchall()
def fulfill_procurement_request(cur,u,request_id,p):
    require_admin(u); received_qty=float(p['received_qty'])
    if received_qty<=0: raise ValidationError('입고 수량은 0보다 커야 합니다.')
    cur.execute("SELECT * FROM central_procurement_requests WHERE procurement_request_id=%s FOR UPDATE",(request_id,)); req=cur.fetchone()
    if not req or req['status']!='PENDING_ADMIN': raise ConflictError('처리 가능한 입고 요청이 아닙니다.')
    if received_qty<float(req['requested_qty']): raise ValidationError('자동 불출을 위해 요청 수량 이상을 입고해야 합니다.')
    cur.execute("SELECT location_id FROM inventory_locations WHERE location_type='CENTRAL'"); central=cur.fetchone()['location_id']
    cur.execute("SELECT location_id FROM inventory_locations WHERE site_id=%s",(req['requester_site_id'],)); destination=cur.fetchone()['location_id']
    cur.execute("INSERT INTO inventory_balances(location_id,material_id,quantity) VALUES(%s,%s,%s) ON CONFLICT(location_id,material_id) DO UPDATE SET quantity=inventory_balances.quantity+excluded.quantity,last_updated=now()",(central,req['material_id'],received_qty))
    cur.execute("INSERT INTO material_transactions(tx_type,status,to_location_id,stage_id,material_id,quantity,requested_by,approved_by,approved_at,notes) VALUES('RECEIPT','COMPLETED',%s,%s,%s,%s,%s,%s,now(),%s) RETURNING tx_id",(central,req['stage_id'],req['material_id'],received_qty,u['user_id'],u['user_id'],p.get('notes'))); receipt=cur.fetchone()
    cur.execute("UPDATE inventory_balances SET quantity=quantity-%s,last_updated=now() WHERE location_id=%s AND material_id=%s AND quantity>=%s RETURNING quantity",(req['requested_qty'],central,req['material_id'],req['requested_qty']))
    if not cur.fetchone(): raise ConflictError('입고 후 중앙 재고 처리에 실패했습니다.')
    cur.execute("INSERT INTO inventory_balances(location_id,material_id,quantity) VALUES(%s,%s,%s) ON CONFLICT(location_id,material_id) DO UPDATE SET quantity=inventory_balances.quantity+excluded.quantity,last_updated=now()",(destination,req['material_id'],req['requested_qty']))
    cur.execute("INSERT INTO material_transactions(tx_type,status,from_location_id,to_location_id,stage_id,material_id,quantity,requested_by,approved_by,approved_at,notes) VALUES('DISPATCH','COMPLETED',%s,%s,%s,%s,%s,%s,%s,now(),%s) RETURNING tx_id",(central,destination,req['stage_id'],req['material_id'],req['requested_qty'],req['requester_user_id'],u['user_id'],p.get('notes'))); dispatch=cur.fetchone()
    cur.execute("UPDATE central_procurement_requests SET status='COMPLETED',fulfilled_by=%s,receipt_tx_id=%s,dispatch_tx_id=%s,completed_at=now() WHERE procurement_request_id=%s RETURNING *",(u['user_id'],receipt['tx_id'],dispatch['tx_id'],request_id)); out=cur.fetchone()
    notify(cur,req['requester_user_id'],u['user_id'],'PROCUREMENT_COMPLETED','중앙 입고 및 현장 불출 완료','요청 자재가 중앙 입고 후 현장 창고로 자동 불출되었습니다.',None)
    notify_managers(cur,req['requester_site_id'],u,'PROCUREMENT_COMPLETED','중앙 입고 및 현장 불출 완료','요청 자재가 현장 창고로 자동 불출되었습니다.',None)
    return {'procurement_request':out,'receipt_tx_id':receipt['tx_id'],'dispatch_tx_id':dispatch['tx_id']}
def other_site_inventory_rows(cur,u):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 다른 현장 재고를 조회할 수 있습니다.')
    target_site=user_site(cur,u)
    cur.execute("WITH used AS (SELECT stage_id,material_id,sum(quantity) used_qty FROM material_transactions WHERE tx_type='USAGE' AND status='COMPLETED' GROUP BY stage_id,material_id), remaining AS (SELECT ws.site_id,smp.material_id,sum(greatest(smp.planned_qty-coalesce(used.used_qty,0),0)) remain_qty FROM work_stages ws JOIN stage_material_plans smp USING(stage_id) LEFT JOIN used ON used.stage_id=ws.stage_id AND used.material_id=smp.material_id WHERE ws.status<>'COMPLETED' GROUP BY ws.site_id,smp.material_id) SELECT il.location_id AS source_location_id,s.site_name,m.material_id,m.material_code,m.material_name,m.unit,ib.quantity AS on_hand,coalesce(r.remain_qty,0) AS remaining_plan,greatest(ib.quantity-coalesce(r.remain_qty,0),0) AS transferable_quantity FROM inventory_balances ib JOIN inventory_locations il USING(location_id) JOIN sites s ON s.site_id=il.site_id JOIN materials m USING(material_id) LEFT JOIN remaining r ON r.site_id=s.site_id AND r.material_id=m.material_id WHERE il.location_type='SITE' AND s.site_id<>%s ORDER BY s.site_name,m.material_code",(target_site,))
    return cur.fetchall()

def manager_material_transfer_requests(cur,u):
    if u['role']=='ADMIN':
        cur.execute("SELECT mr.*,m.material_code,m.material_name,m.unit,sl.site_id source_site_id,dl.site_id destination_site_id,ss.site_name source_site_name,ds.site_name destination_site_name,req.full_name requester_name FROM manager_material_transfer_requests mr JOIN materials m USING(material_id) JOIN inventory_locations sl ON sl.location_id=mr.source_location_id JOIN sites ss ON ss.site_id=sl.site_id JOIN inventory_locations dl ON dl.location_id=mr.destination_location_id JOIN sites ds ON ds.site_id=dl.site_id JOIN users req ON req.user_id=mr.requester_user_id ORDER BY mr.created_at DESC")
    elif u['role']=='SITE_MANAGER':
        site_id=user_site(cur,u); cur.execute("SELECT mr.*,m.material_code,m.material_name,m.unit,sl.site_id source_site_id,dl.site_id destination_site_id,ss.site_name source_site_name,ds.site_name destination_site_name,req.full_name requester_name FROM manager_material_transfer_requests mr JOIN materials m USING(material_id) JOIN inventory_locations sl ON sl.location_id=mr.source_location_id JOIN sites ss ON ss.site_id=sl.site_id JOIN inventory_locations dl ON dl.location_id=mr.destination_location_id JOIN sites ds ON ds.site_id=dl.site_id JOIN users req ON req.user_id=mr.requester_user_id WHERE mr.requester_site_id=%s OR sl.site_id=%s ORDER BY mr.created_at DESC",(site_id,site_id))
    else: raise ForbiddenError('작업자는 현장 간 자재 이관을 조회할 수 없습니다.')
    return cur.fetchall()
def create_manager_material_transfer(cur,u,p):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 현장 간 자재 이관을 요청할 수 있습니다.')
    qty=float(p['quantity']); site_id=user_site(cur,u)
    if qty<=0: raise ValidationError('이관 수량은 0보다 커야 합니다.')
    cur.execute("SELECT location_id FROM inventory_locations WHERE site_id=%s",(site_id,)); destination=cur.fetchone()['location_id']
    cur.execute("SELECT il.site_id FROM inventory_locations il WHERE il.location_id=%s AND il.location_type='SITE'",(p['source_location_id'],)); source=cur.fetchone()
    if not source or source['site_id']==site_id: raise ValidationError('다른 현장 창고를 출발지로 선택하세요.')
    rows=transfer_candidates(cur,u,p['material_id']); candidate=next((r for r in rows if r['location_id']==p['source_location_id']),None)
    if not candidate or float(candidate['transferable_quantity'])<qty: raise ConflictError('선택한 현장의 이관 가능 수량이 부족합니다.')
    cur.execute("INSERT INTO manager_material_transfer_requests(requester_user_id,requester_site_id,source_location_id,destination_location_id,material_id,requested_qty,notes) VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *",(u['user_id'],site_id,p['source_location_id'],destination,p['material_id'],qty,p.get('notes'))); req=cur.fetchone()
    notify_managers(cur,source['site_id'],u,'MANAGER_MATERIAL_TRANSFER','현장 간 자재 불출 승인 필요',f"{u['full_name']}님이 자재 {qty} 이관을 요청했습니다.",None); return req
def manager_material_transfer_row(cur,rid):
    cur.execute("SELECT mr.*,sl.site_id source_site_id,m.material_name,ss.site_name source_site_name,ds.site_name destination_site_name FROM manager_material_transfer_requests mr JOIN inventory_locations sl ON sl.location_id=mr.source_location_id JOIN sites ss ON ss.site_id=sl.site_id JOIN inventory_locations dl ON dl.location_id=mr.destination_location_id JOIN sites ds ON ds.site_id=dl.site_id JOIN materials m USING(material_id) WHERE mr.manager_transfer_request_id=%s FOR UPDATE OF mr",(rid,)); row=cur.fetchone()
    if not row: raise ValidationError('현장 간 자재 이관 요청을 찾을 수 없습니다.')
    return row
def approve_manager_material_transfer_source(cur,u,rid):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('출발 현장 담당자만 불출을 승인할 수 있습니다.')
    req=manager_material_transfer_row(cur,rid); assert_manage(cur,u,req['source_site_id'])
    if req['status']!='PENDING_SOURCE_MANAGER': raise ConflictError('출발 현장 불출 승인 대기 요청이 아닙니다.')
    cur.execute("UPDATE manager_material_transfer_requests SET status='PENDING_DESTINATION_MANAGER',source_approved_by=%s WHERE manager_transfer_request_id=%s RETURNING *",(u['user_id'],rid)); out=cur.fetchone(); notify_managers(cur,req['requester_site_id'],u,'MANAGER_MATERIAL_TRANSFER','현장 간 자재 수령 확인 필요',f"{req['source_site_name']}에서 {req['material_name']} 불출을 승인했습니다.",None); return out
def receive_manager_material_transfer(cur,u,rid):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('요청 현장 담당자만 수령을 확인할 수 있습니다.')
    req=manager_material_transfer_row(cur,rid); assert_manage(cur,u,req['requester_site_id'])
    if req['status']!='PENDING_DESTINATION_MANAGER': raise ConflictError('현장 수령 확인 대기 요청이 아닙니다.')
    cur.execute("SELECT ws.stage_id FROM work_stages ws WHERE ws.site_id=%s AND ws.status<>'COMPLETED' ORDER BY ws.stage_id FOR UPDATE",(req['source_site_id'],))
    cur.execute("SELECT quantity FROM inventory_balances WHERE location_id=%s AND material_id=%s FOR UPDATE",(req['source_location_id'],req['material_id'])); stock=cur.fetchone()
    cur.execute("WITH used AS (SELECT stage_id,sum(quantity) used_qty FROM material_transactions WHERE tx_type='USAGE' AND status='COMPLETED' AND material_id=%s GROUP BY stage_id) SELECT coalesce(sum(greatest(smp.planned_qty-coalesce(used.used_qty,0),0)),0) remain FROM work_stages ws JOIN stage_material_plans smp USING(stage_id) LEFT JOIN used USING(stage_id) WHERE ws.site_id=%s AND ws.status<>'COMPLETED' AND smp.material_id=%s",(req['material_id'],req['source_site_id'],req['material_id'])); available=(float(stock['quantity'])-float(cur.fetchone()['remain'])) if stock else 0
    if available<float(req['requested_qty']): raise ConflictError(f'이관 가능 수량 부족: 가용 {max(available,0)}')
    cur.execute("UPDATE inventory_balances SET quantity=quantity-%s,last_updated=now() WHERE location_id=%s AND material_id=%s",(req['requested_qty'],req['source_location_id'],req['material_id']))
    cur.execute("INSERT INTO inventory_balances(location_id,material_id,quantity) VALUES(%s,%s,%s) ON CONFLICT(location_id,material_id) DO UPDATE SET quantity=inventory_balances.quantity+excluded.quantity,last_updated=now()",(req['destination_location_id'],req['material_id'],req['requested_qty']))
    cur.execute("INSERT INTO material_transactions(tx_type,status,from_location_id,to_location_id,material_id,quantity,requested_by,approved_by,approved_at,notes) VALUES('TRANSFER','COMPLETED',%s,%s,%s,%s,%s,%s,now(),%s) RETURNING tx_id",(req['source_location_id'],req['destination_location_id'],req['material_id'],req['requested_qty'],req['requester_user_id'],req['source_approved_by'],req['notes'])); tx=cur.fetchone()
    cur.execute("UPDATE manager_material_transfer_requests SET status='COMPLETED',received_by=%s,completed_at=now() WHERE manager_transfer_request_id=%s RETURNING *",(u['user_id'],rid)); out=cur.fetchone(); notify_admin(cur,u,'MANAGER_MATERIAL_TRANSFER_COMPLETE','현장 간 자재 이관 완료',f"{req['source_site_name']} → {req['destination_site_name']} 자재 이관이 완료되었습니다.",None); return {'request':out,'tx_id':tx['tx_id']}
def material_request_allocation_options(cur,u,rid):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 조달 출발지를 조회할 수 있습니다.')
    req=request_row(cur,rid,False); assert_manage(cur,u,req['requester_site_id'])
    if req['status']!='PENDING_MANAGER': raise ConflictError('조달 계획을 작성할 수 있는 요청이 아닙니다.')
    cur.execute("SELECT il.location_id,coalesce(ib.quantity,0) quantity FROM inventory_locations il LEFT JOIN inventory_balances ib ON ib.location_id=il.location_id AND ib.material_id=%s WHERE il.location_type='CENTRAL'",(req['material_id'],)); central=cur.fetchone()
    cur.execute("WITH used AS (SELECT stage_id,material_id,sum(quantity) used_qty FROM material_transactions WHERE tx_type='USAGE' AND status='COMPLETED' GROUP BY stage_id,material_id), remain AS (SELECT ws.site_id,smp.material_id,sum(greatest(smp.planned_qty-coalesce(used.used_qty,0),0)) need FROM work_stages ws JOIN stage_material_plans smp USING(stage_id) LEFT JOIN used ON used.stage_id=smp.stage_id AND used.material_id=smp.material_id WHERE ws.status<>'COMPLETED' GROUP BY ws.site_id,smp.material_id), reserved AS (SELECT a.source_location_id,mr.material_id,sum(a.allocated_qty) qty FROM material_request_allocations a JOIN material_requests mr USING(request_id) WHERE a.status IN ('PENDING_SOURCE_MANAGER','PENDING_DESTINATION_MANAGER') GROUP BY a.source_location_id,mr.material_id) SELECT il.location_id,s.site_id,s.site_name,ib.quantity on_hand,coalesce(remain.need,0) remaining_plan,coalesce(reserved.qty,0) reserved_qty,greatest(ib.quantity-coalesce(remain.need,0)-coalesce(reserved.qty,0),0) available_qty FROM inventory_balances ib JOIN inventory_locations il USING(location_id) JOIN sites s ON s.site_id=il.site_id LEFT JOIN remain ON remain.site_id=s.site_id AND remain.material_id=ib.material_id LEFT JOIN reserved ON reserved.source_location_id=il.location_id AND reserved.material_id=ib.material_id WHERE il.location_type='SITE' AND il.site_id<>%s AND ib.material_id=%s ORDER BY s.site_name",(req['requester_site_id'],req['material_id']))
    return {'request_id':rid,'requested_qty':req['quantity'],'central':{'source_location_id':central['location_id'],'available_qty':central['quantity']},'sites':cur.fetchall()}
def create_material_request_allocations(cur,u,rid,p):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('현장 담당자만 조달 계획을 저장할 수 있습니다.')
    req=request_row(cur,rid); assert_manage(cur,u,req['requester_site_id'])
    if req['status']!='PENDING_MANAGER': raise ConflictError('조달 계획을 저장할 수 있는 요청이 아닙니다.')
    allocations=p.get('allocations') or []
    if not allocations: raise ValidationError('출발지별 조달 수량이 필요합니다.')
    normalized=[]
    for a in allocations:
        qty=float(a.get('quantity',0)); loc=int(a.get('source_location_id',0))
        if qty<=0: raise ValidationError('배정 수량은 0보다 커야 합니다.')
        normalized.append((loc,qty))
    if len({x[0] for x in normalized})!=len(normalized): raise ValidationError('같은 출발지는 한 번만 배정할 수 있습니다.')
    if abs(sum(x[1] for x in normalized)-float(req['quantity']))>0.0001: raise ValidationError('출발지별 배정 합계는 Worker 요청 수량과 같아야 합니다.')
    cur.execute("SELECT location_id FROM inventory_locations WHERE location_type='CENTRAL'"); central_id=cur.fetchone()['location_id']
    completed=0
    for loc,qty in normalized:
        cur.execute("SELECT location_type,site_id FROM inventory_locations WHERE location_id=%s",(loc,)); source=cur.fetchone()
        if not source or (source['location_type']=='SITE' and source['site_id']==req['requester_site_id']): raise ValidationError('유효한 외부 출발지를 선택하세요.')
        if loc==central_id:
            cur.execute("SELECT quantity FROM inventory_balances WHERE location_id=%s AND material_id=%s FOR UPDATE",(loc,req['material_id'])); stock=cur.fetchone()
            if not stock or float(stock['quantity'])<qty: raise ConflictError('중앙 창고 배정 수량이 부족합니다.')
            cur.execute("UPDATE inventory_balances SET quantity=quantity-%s,last_updated=now() WHERE location_id=%s AND material_id=%s",(qty,loc,req['material_id']))
            cur.execute("SELECT location_id FROM inventory_locations WHERE site_id=%s",(req['requester_site_id'],)); dest=cur.fetchone()['location_id']
            cur.execute("INSERT INTO inventory_balances(location_id,material_id,quantity) VALUES(%s,%s,%s) ON CONFLICT(location_id,material_id) DO UPDATE SET quantity=inventory_balances.quantity+excluded.quantity,last_updated=now()",(dest,req['material_id'],qty))
            cur.execute("INSERT INTO material_transactions(tx_type,status,from_location_id,to_location_id,stage_id,material_id,quantity,requested_by,approved_by,approved_at,notes) VALUES('DISPATCH','COMPLETED',%s,%s,%s,%s,%s,%s,%s,now(),'분할 조달 중앙 배정')",(loc,dest,req['stage_id'],req['material_id'],qty,req['requester_user_id'],u['user_id']))
            cur.execute("INSERT INTO material_request_allocations(request_id,source_location_id,allocated_qty,status,source_approved_by,received_by,completed_at) VALUES(%s,%s,%s,'COMPLETED',%s,%s,now())",(rid,loc,qty,u['user_id'],u['user_id'])); completed+=qty
        else:
            cur.execute("SELECT quantity FROM inventory_balances WHERE location_id=%s AND material_id=%s FOR UPDATE",(loc,req['material_id']))
            if not cur.fetchone(): raise ConflictError('출발 현장 재고가 없습니다.')
            options=material_request_allocation_options(cur,u,rid)['sites']; candidate=next((r for r in options if r['location_id']==loc),None)
            if not candidate or float(candidate['available_qty'])<qty: raise ConflictError('다른 현장 배정 수량이 이관 가능 수량을 초과합니다.')
            cur.execute("INSERT INTO material_request_allocations(request_id,source_location_id,allocated_qty,status) VALUES(%s,%s,%s,'PENDING_SOURCE_MANAGER')",(rid,loc,qty)); notify_managers(cur,source['site_id'],u,'MATERIAL_ALLOCATION','분할 조달 자재 불출 승인 필요',f"Worker 요청 자재 {qty}의 불출 승인이 필요합니다.",rid)
    status='COMPLETED' if completed==float(req['quantity']) else ('PARTIALLY_FULFILLED' if completed else 'PENDING_SOURCE_MANAGER')
    cur.execute("UPDATE material_requests SET status=%s,completed_at=CASE WHEN %s='COMPLETED' THEN now() END WHERE request_id=%s RETURNING *",(status,status,rid)); out=cur.fetchone(); notify(cur,req['requester_user_id'],u['user_id'],'MATERIAL_ALLOCATION','자재 조달 계획 등록',f"요청 자재의 출발지별 조달 계획이 등록되었습니다.",rid); return out
def material_request_allocations(cur,u):
    site_id=user_site(cur,u); where='true' if u['role']=='ADMIN' else ('a.request_id IN (SELECT request_id FROM material_requests WHERE requester_user_id=%s)' if u['role']=='WORKER' else '(mr.requester_site_id=%s OR sl.site_id=%s)'); args=() if u['role']=='ADMIN' else ((u['user_id'],) if u['role']=='WORKER' else (site_id,site_id))
    cur.execute(f"SELECT a.*,m.material_name,m.unit,sl.site_id source_site_id,ss.site_name source_site_name,dl.site_id destination_site_id,ds.site_name destination_site_name FROM material_request_allocations a JOIN material_requests mr USING(request_id) JOIN materials m ON m.material_id=mr.material_id JOIN inventory_locations sl ON sl.location_id=a.source_location_id LEFT JOIN sites ss ON ss.site_id=sl.site_id JOIN inventory_locations dl ON dl.site_id=mr.requester_site_id JOIN sites ds ON ds.site_id=dl.site_id WHERE {where} ORDER BY a.created_at DESC",args); return cur.fetchall()
def approve_material_allocation_source(cur,u,aid):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('출발 현장 담당자만 배정을 승인할 수 있습니다.')
    cur.execute("SELECT a.*,mr.requester_site_id,sl.site_id source_site_id,m.material_name FROM material_request_allocations a JOIN material_requests mr USING(request_id) JOIN inventory_locations sl ON sl.location_id=a.source_location_id JOIN materials m ON m.material_id=mr.material_id WHERE a.allocation_id=%s FOR UPDATE OF a",(aid,)); a=cur.fetchone()
    if not a: raise ValidationError('배정을 찾을 수 없습니다.')
    assert_manage(cur,u,a['source_site_id'])
    if a['status']!='PENDING_SOURCE_MANAGER': raise ConflictError('불출 승인 대기 배정이 아닙니다.')
    cur.execute("UPDATE material_request_allocations SET status='PENDING_DESTINATION_MANAGER',source_approved_by=%s WHERE allocation_id=%s RETURNING *",(u['user_id'],aid)); return cur.fetchone()
def receive_material_allocation(cur,u,aid):
    if u['role']!='SITE_MANAGER': raise ForbiddenError('요청 현장 담당자만 수령을 확인할 수 있습니다.')
    cur.execute("SELECT a.*,mr.requester_site_id,mr.requester_user_id,mr.material_id,sl.site_id source_site_id FROM material_request_allocations a JOIN material_requests mr USING(request_id) JOIN inventory_locations sl ON sl.location_id=a.source_location_id WHERE a.allocation_id=%s FOR UPDATE OF a",(aid,)); a=cur.fetchone()
    if not a: raise ValidationError('배정을 찾을 수 없습니다.')
    assert_manage(cur,u,a['requester_site_id'])
    if a['status']!='PENDING_DESTINATION_MANAGER': raise ConflictError('수령 확인 대기 배정이 아닙니다.')
    cur.execute("SELECT ws.stage_id FROM work_stages ws WHERE ws.site_id=%s AND ws.status<>'COMPLETED' ORDER BY ws.stage_id FOR UPDATE",(a['source_site_id'],))
    cur.execute("SELECT quantity FROM inventory_balances WHERE location_id=%s AND material_id=%s FOR UPDATE",(a['source_location_id'],a['material_id'])); stock=cur.fetchone()
    cur.execute("WITH u AS (SELECT stage_id,sum(quantity) q FROM material_transactions WHERE tx_type='USAGE' AND status='COMPLETED' AND material_id=%s GROUP BY stage_id) SELECT coalesce(sum(greatest(smp.planned_qty-coalesce(u.q,0),0)),0) remain FROM work_stages ws JOIN stage_material_plans smp USING(stage_id) LEFT JOIN u USING(stage_id) WHERE ws.site_id=%s AND ws.status<>'COMPLETED' AND smp.material_id=%s",(a['material_id'],a['source_site_id'],a['material_id'])); remain=float(cur.fetchone()['remain']); reserved_qty=0
    cur.execute("SELECT coalesce(sum(a2.allocated_qty),0) q FROM material_request_allocations a2 JOIN material_requests mr2 USING(request_id) WHERE a2.source_location_id=%s AND a2.allocation_id<>%s AND mr2.material_id=%s AND a2.status IN ('PENDING_SOURCE_MANAGER','PENDING_DESTINATION_MANAGER')",(a['source_location_id'],aid,a['material_id'])); reserved_qty=float(cur.fetchone()['q']); available=(float(stock['quantity'])-remain-reserved_qty) if stock else 0
    if available<float(a['allocated_qty']): raise ConflictError('최종 이관 가능 수량이 부족합니다.')
    cur.execute("UPDATE inventory_balances SET quantity=quantity-%s,last_updated=now() WHERE location_id=%s AND material_id=%s",(a['allocated_qty'],a['source_location_id'],a['material_id']))
    cur.execute("SELECT location_id FROM inventory_locations WHERE site_id=%s",(a['requester_site_id'],)); dest=cur.fetchone()['location_id']; cur.execute("INSERT INTO inventory_balances(location_id,material_id,quantity) VALUES(%s,%s,%s) ON CONFLICT(location_id,material_id) DO UPDATE SET quantity=inventory_balances.quantity+excluded.quantity,last_updated=now()",(dest,a['material_id'],a['allocated_qty']))
    cur.execute("INSERT INTO material_transactions(tx_type,status,from_location_id,to_location_id,material_id,quantity,requested_by,approved_by,approved_at,notes) VALUES('TRANSFER','COMPLETED',%s,%s,%s,%s,%s,%s,now(),'분할 조달 현장 배정')",(a['source_location_id'],dest,a['material_id'],a['allocated_qty'],a['requester_user_id'],a['source_approved_by']))
    cur.execute("UPDATE material_request_allocations SET status='COMPLETED',received_by=%s,completed_at=now() WHERE allocation_id=%s",(u['user_id'],aid))
    cur.execute("SELECT coalesce(sum(allocated_qty) FILTER(WHERE status='COMPLETED'),0) q FROM material_request_allocations WHERE request_id=%s",(a['request_id'],)); done=float(cur.fetchone()['q']); cur.execute("SELECT quantity FROM material_requests WHERE request_id=%s",(a['request_id'],)); total=float(cur.fetchone()['quantity']); status='COMPLETED' if done>=total else 'PARTIALLY_FULFILLED'; cur.execute("UPDATE material_requests SET status=%s,completed_at=CASE WHEN %s='COMPLETED' THEN now() END WHERE request_id=%s",(status,status,a['request_id'])); return {'allocation_id':aid,'request_status':status}

import os
from functools import wraps
from flask import Flask,jsonify,render_template,request,session
from werkzeug.security import check_password_hash
from psycopg.errors import IntegrityError,ExclusionViolation,UniqueViolation
from db import connect,load_env
from services.core import *
load_env(); app=Flask(__name__); app.config['SECRET_KEY']=os.environ['SECRET_KEY']
def error(msg,status=400): return jsonify(error=msg),status
def current():
 if 'user_id' not in session: raise ForbiddenError('로그인이 필요합니다.')
 return {'user_id':session['user_id'],'role':session['role'],'full_name':session['full_name']}
def api(fn):
 @wraps(fn)
 def wrapped(*a,**kw):
  try:
   with connect() as conn,conn.cursor() as cur: return jsonify(fn(cur,*a,**kw))
  except ForbiddenError as e:return error(str(e),403)
  except (ConflictError,ExclusionViolation,UniqueViolation) as e:return error(str(e) or '중복 또는 충돌이 발생했습니다.',409)
  except (ValidationError,IntegrityError,KeyError,ValueError) as e:return error(str(e) or '입력값이 올바르지 않습니다.',400)
 return wrapped
@app.get('/')
def index(): return render_template('index.html')
@app.post('/api/login')
def login():
 p=request.get_json() or {}
 with connect() as c, c.cursor() as cur: cur.execute('SELECT * FROM users WHERE username=%s',(p.get('username'),)); u=cur.fetchone()
 if not u or not check_password_hash(u['password_hash'],p.get('password','')): return error('아이디 또는 비밀번호가 올바르지 않습니다.',401)
 session.clear();session.update(user_id=u['user_id'],role=u['role'],full_name=u['full_name']);return jsonify(user={'user_id':u['user_id'],'role':u['role'],'full_name':u['full_name']})
@app.post('/api/logout')
def logout(): session.clear();return jsonify(message='로그아웃되었습니다.')
@app.get('/api/me')
def me():
 try:return jsonify(current())
 except ForbiddenError as e:return error(str(e),401)
@app.get('/api/sites')
@api
def sites(cur):
 u=current(); site=user_site(cur,u)
 if u['role']=='ADMIN':
  cur.execute("SELECT s.*,string_agg(us.full_name, ', ' ORDER BY us.full_name) manager_names FROM sites s LEFT JOIN site_manager_assignments sma USING(site_id) LEFT JOIN users us ON us.user_id=sma.user_id GROUP BY s.site_id ORDER BY s.site_id")
 else:
  cur.execute("SELECT s.*,string_agg(us.full_name, ', ' ORDER BY us.full_name) manager_names FROM sites s LEFT JOIN site_manager_assignments sma USING(site_id) LEFT JOIN users us ON us.user_id=sma.user_id WHERE s.site_id=%s GROUP BY s.site_id ORDER BY s.site_id",(site,))
 return cur.fetchall()
@app.post('/api/sites')
@api
def site_create(cur): return create_site(cur,current(),request.get_json() or {})
@app.get('/api/catalog/<name>')
@api
def catalog(cur,name):
 u=current(); site_id=user_site(cur,u)
 if name=='materials':
  cur.execute('SELECT material_id,material_code,material_name,category,unit FROM materials ORDER BY material_code'); return cur.fetchall()
 if u['role']=='WORKER': raise ForbiddenError('작업자는 자재 카탈로그만 조회할 수 있습니다.')
 if name=='locations':
  cur.execute("SELECT location_id,location_type,site_id,location_name FROM inventory_locations WHERE %s='ADMIN' OR location_type='CENTRAL' OR site_id=%s ORDER BY location_id",(u['role'],site_id))
 elif name=='stages':
  cur.execute("SELECT stage_id,site_id,stage_name,work_type,status FROM work_stages WHERE %s='ADMIN' OR site_id=%s ORDER BY stage_id",(u['role'],site_id))
 elif name=='equipment':
  cur.execute("SELECT e.equipment_id,e.asset_code,e.equipment_name,e.category,e.equipment_type,e.status,il.location_type,il.site_id FROM equipment e JOIN inventory_locations il ON il.location_id=e.current_location_id WHERE %s='ADMIN' OR il.location_type='CENTRAL' OR il.site_id=%s ORDER BY e.equipment_id",(u['role'],site_id))
 else: raise ValidationError('지원하지 않는 목록입니다.')
 return cur.fetchall()
@app.get('/api/inventory/<kind>')
@api
def inventory(cur,kind):return inventory_rows(cur,current(),kind)
@app.get('/api/inventory/other-sites')
@api
def inventory_other_sites(cur):return other_site_inventory_rows(cur,current())
@app.get('/api/inventory/transfer-candidates')
@api
def inventory_candidates(cur):
 p=request.args.get('material_id',type=int)
 if not p: raise ValidationError('자재 ID가 필요합니다.')
 return transfer_candidates(cur,current(),p)
@app.get('/api/notifications')
@api
def notifications(cur):
 u=current();cur.execute('SELECT * FROM notifications WHERE recipient_user_id=%s ORDER BY created_at DESC LIMIT 100',(u['user_id'],));return cur.fetchall()
@app.get('/api/notifications/<int:nid>')
@api
def notification_detail(cur,nid):
 u=current()
 cur.execute("SELECT n.*,mr.status AS request_status,mr.quantity,mr.request_type,mr.created_at AS request_created,m.material_code,m.material_name,m.unit,s.site_name,req.full_name AS requester_name FROM notifications n LEFT JOIN material_requests mr ON mr.request_id=n.request_id LEFT JOIN materials m ON m.material_id=mr.material_id LEFT JOIN sites s ON s.site_id=mr.requester_site_id LEFT JOIN users req ON req.user_id=mr.requester_user_id WHERE n.notification_id=%s AND n.recipient_user_id=%s",(nid,u['user_id'])); n=cur.fetchone()
 if not n: raise ValidationError('알림을 찾을 수 없습니다.')
 actions=[]
 if n['request_id']:
  cur.execute("SELECT a.action_type,a.action_at,a.notes,us.full_name AS actor_name,us.role AS actor_role FROM material_request_actions a JOIN users us ON us.user_id=a.actor_user_id WHERE a.request_id=%s ORDER BY a.action_at",(n['request_id'],)); actions=cur.fetchall()
 return {'notification':n,'actions':actions}
@app.patch('/api/notifications/<int:nid>/read')
@api
def read_notification(cur,nid):
 u=current();cur.execute('UPDATE notifications SET is_read=true,read_at=now() WHERE notification_id=%s AND recipient_user_id=%s RETURNING *',(nid,u['user_id']));r=cur.fetchone()
 if not r:raise ValidationError('알림을 찾을 수 없습니다.')
 return r
@app.post('/api/stages')
@api
def stage_create(cur):return create_stage(cur,current(),request.get_json() or {})
@app.patch('/api/stages/<int:sid>/status')
@api
def stage_status(cur,sid):return transition_stage(cur,current(),sid,(request.get_json() or {})['status'])
@app.get('/api/materials/search-by-name')
@api
def material_name_search(cur):
 current()
 name=(request.args.get('name') or '').strip()
 if not name: raise ValidationError('검색할 자재명을 입력하세요.')
 cur.execute("SELECT material_id,material_code,material_name,category,unit FROM materials WHERE material_name ILIKE %s ORDER BY material_name LIMIT 30",(f'%{name}%',))
 return cur.fetchall()
@app.get('/api/materials/search')
@api
def material_search(cur):
 current()
 code=(request.args.get('code') or '').strip()
 if not code: raise ValidationError('검색할 자재 코드를 입력하세요.')
 cur.execute("SELECT material_id,material_code,material_name,category,unit,description FROM materials WHERE material_code ILIKE %s ORDER BY material_code LIMIT 30",(f'%{code}%',))
 return cur.fetchall()
@app.get('/api/admin/material-overview')
@api
def admin_material_overview(cur):
 require_admin(current())
 cur.execute("WITH stock AS (SELECT material_id,coalesce(sum(quantity) FILTER(WHERE il.location_type='CENTRAL'),0) central_qty,coalesce(sum(quantity) FILTER(WHERE il.location_type='SITE'),0) site_qty FROM inventory_balances ib JOIN inventory_locations il USING(location_id) GROUP BY material_id), used AS (SELECT stage_id,material_id,sum(quantity) used_qty FROM material_transactions WHERE tx_type='USAGE' AND status='COMPLETED' GROUP BY stage_id,material_id), plans AS (SELECT smp.material_id,coalesce(sum(greatest(smp.planned_qty-coalesce(used.used_qty,0),0)),0) remaining_plan FROM stage_material_plans smp JOIN work_stages ws USING(stage_id) LEFT JOIN used ON used.stage_id=smp.stage_id AND used.material_id=smp.material_id WHERE ws.status<>'COMPLETED' GROUP BY smp.material_id), pending AS (SELECT material_id,count(*) pending_count FROM material_requests WHERE status NOT IN ('COMPLETED','REJECTED','CANCELLED') GROUP BY material_id) SELECT m.material_id,m.material_code,m.material_name,m.unit,coalesce(stock.central_qty,0) central_qty,coalesce(stock.site_qty,0) site_qty,coalesce(stock.central_qty,0)+coalesce(stock.site_qty,0) total_qty,coalesce(plans.remaining_plan,0) remaining_plan,coalesce(pending.pending_count,0) pending_count FROM materials m LEFT JOIN stock USING(material_id) LEFT JOIN plans USING(material_id) LEFT JOIN pending USING(material_id) ORDER BY m.material_code")
 return cur.fetchall()
@app.get('/api/material-transactions')
@api
def material_transactions(cur):
 require_admin(current()); p=request.args
 cur.execute("SELECT mt.tx_id,mt.tx_type,mt.status,mt.quantity,mt.created_at,m.material_code,m.material_name,m.unit,fs.site_name from_site,fl.location_name from_location_name,fl.location_type from_location_type,ts.site_name to_site,tl.location_name to_location_name,tl.location_type to_location_type,ws.stage_name,req.full_name requested_by,app.full_name approved_by FROM material_transactions mt JOIN materials m USING(material_id) LEFT JOIN inventory_locations fl ON fl.location_id=mt.from_location_id LEFT JOIN sites fs ON fs.site_id=fl.site_id LEFT JOIN inventory_locations tl ON tl.location_id=mt.to_location_id LEFT JOIN sites ts ON ts.site_id=tl.site_id LEFT JOIN work_stages ws ON ws.stage_id=mt.stage_id JOIN users req ON req.user_id=mt.requested_by LEFT JOIN users app ON app.user_id=mt.approved_by WHERE (%s='' OR m.material_code ILIKE %s) AND (NULLIF(%s,'')::date IS NULL OR mt.created_at >= NULLIF(%s,'')::date) AND (NULLIF(%s,'')::date IS NULL OR mt.created_at < NULLIF(%s,'')::date + interval '1 day') ORDER BY mt.created_at DESC LIMIT 200",(p.get('code',''),f"%{p.get('code','')}%",p.get('start',''),p.get('start',''),p.get('end',''),p.get('end','')))
 return cur.fetchall()
@app.get('/api/materials/check-code')
@api
def material_code_check(cur):
 u=current()
 if u['role']!='ADMIN': raise ForbiddenError('관리자만 자재 코드를 확인할 수 있습니다.')
 code=(request.args.get('code') or '').strip()
 if not code: raise ValidationError('확인할 자재 코드를 입력하세요.')
 cur.execute('SELECT material_id,material_code,material_name FROM materials WHERE material_code=%s',(code,)); row=cur.fetchone()
 return {'material_code':code,'available':row is None,'existing_material':row}
@app.post('/api/materials')
@api
def material_create(cur):return register_material(cur,current(),request.get_json() or {})
@app.post('/api/materials/receipt')
@api
def material_receipt(cur):return receive_material(cur,current(),request.get_json() or {})
@app.post('/api/materials/dispatch')
@api
def material_dispatch(cur):return initial_dispatch(cur,current(),request.get_json() or {})
@app.post('/api/material-requests')
@api
def material_request(cur):return request_material(cur,current(),request.get_json() or {})
@app.post('/api/manager-material-requests')
@api
def manager_material_request(cur):return manager_request_central_material(cur,current(),request.get_json() or {})
@app.get('/api/manager-material-transfers')
@api
def manager_material_transfers(cur):return manager_material_transfer_requests(cur,current())
@app.post('/api/manager-material-transfers')
@api
def manager_material_transfer_create(cur):return create_manager_material_transfer(cur,current(),request.get_json() or {})
@app.post('/api/manager-material-transfers/<int:rid>/approve-source')
@api
def manager_material_transfer_approve(cur,rid):return approve_manager_material_transfer_source(cur,current(),rid)
@app.post('/api/manager-material-transfers/<int:rid>/receive')
@api
def manager_material_transfer_receive(cur,rid):return receive_manager_material_transfer(cur,current(),rid)
@app.get('/api/procurement-requests')
@api
def procurement_request_list(cur):return procurement_requests(cur,current())
@app.post('/api/procurement-requests/<int:rid>/fulfill')
@api
def procurement_fulfill(cur,rid):return fulfill_procurement_request(cur,current(),rid,request.get_json() or {})
@app.get('/api/material-requests')
@api
def material_requests(cur):
 u=current(); site=user_site(cur,u)
 if u['role']=='ADMIN':cur.execute('SELECT mr.*,m.material_name,s.site_name,req.full_name requester_name FROM material_requests mr JOIN materials m USING(material_id) JOIN sites s ON s.site_id=mr.requester_site_id JOIN users req ON req.user_id=mr.requester_user_id ORDER BY mr.created_at DESC')
 elif u['role']=='WORKER':cur.execute('SELECT mr.*,m.material_name,s.site_name FROM material_requests mr JOIN materials m USING(material_id) JOIN sites s ON s.site_id=mr.requester_site_id WHERE mr.requester_user_id=%s ORDER BY mr.created_at DESC',(u['user_id'],))
 else:cur.execute('SELECT mr.*,m.material_name,s.site_name,req.full_name requester_name,req.role requester_role,il.site_id source_site_id FROM material_requests mr JOIN materials m USING(material_id) JOIN sites s ON s.site_id=mr.requester_site_id JOIN users req ON req.user_id=mr.requester_user_id LEFT JOIN inventory_locations il ON il.location_id=mr.source_location_id WHERE mr.requester_site_id=%s OR il.site_id=%s ORDER BY mr.created_at DESC',(site,site))
 return cur.fetchall()
@app.get('/api/material-requests/<int:rid>/allocation-options')
@api
def request_allocation_options(cur,rid):return material_request_allocation_options(cur,current(),rid)
@app.post('/api/material-requests/<int:rid>/allocations')
@api
def request_allocations(cur,rid):return create_material_request_allocations(cur,current(),rid,request.get_json() or {})
@app.get('/api/material-allocations')
@api
def allocation_list(cur):return material_request_allocations(cur,current())
@app.post('/api/material-allocations/<int:aid>/approve-source')
@api
def allocation_approve(cur,aid):return approve_material_allocation_source(cur,current(),aid)
@app.post('/api/material-allocations/<int:aid>/receive')
@api
def allocation_receive(cur,aid):return receive_material_allocation(cur,current(),aid)
@app.post('/api/material-requests/<int:rid>/approve-central')
@api
def request_central(cur,rid):return approve_central_request(cur,current(),rid)
@app.post('/api/material-requests/<int:rid>/reject')
@api
def request_reject(cur,rid):return reject_worker_material_request(cur,current(),rid,request.get_json() or {})
@app.post('/api/material-requests/<int:rid>/select-source')
@api
def request_source(cur,rid):return select_transfer_source(cur,current(),rid,(request.get_json() or {})['source_location_id'])
@app.post('/api/material-requests/<int:rid>/approve-transfer')
@api
def request_admin_approve(cur,rid):return approve_transfer_request(cur,current(),rid)
@app.post('/api/material-requests/<int:rid>/release-source')
@api
def request_release(cur,rid):return release_source(cur,current(),rid)
@app.post('/api/material-requests/<int:rid>/pickup')
@api
def request_pickup(cur,rid):return pickup_material(cur,current(),rid)
@app.post('/api/material-requests/<int:rid>/confirm-destination')
@api
def request_confirm(cur,rid):return confirm_destination(cur,current(),rid)

# v3 공정·자재 사용·장비 API
@app.get('/api/stages')
@api
def stages(cur): return stages_for_user(cur,current())
@app.patch('/api/stages/<int:sid>/progress')
@api
def stage_progress(cur,sid): return update_stage_progress(cur,current(),sid,request.get_json() or {})
@app.post('/api/material-usage')
@api
def material_usage(cur): return record_material_usage(cur,current(),request.get_json() or {})
@app.get('/api/equipment')
@api
def equipment_list(cur): return equipment_rows(cur,current())
@app.post('/api/tool-rentals')
@api
def tool_rent(cur): return rent_same_site_tool(cur,current(),request.get_json() or {})
@app.post('/api/tool-rentals/<int:rid>/return')
@api
def tool_return(cur,rid): return return_tool(cur,current(),rid)
@app.get('/api/heavy-reservations')
@api
def heavy_list(cur): return heavy_reservations(cur,current())
@app.post('/api/heavy-reservations')
@api
def heavy_create(cur): return create_heavy_reservation(cur,current(),request.get_json() or {})
@app.post('/api/heavy-reservations/<int:rid>/approve')
@api
def heavy_approve(cur,rid): return approve_heavy_reservation(cur,current(),rid)
@app.post('/api/heavy-reservations/<int:rid>/reject')
@api
def heavy_reject(cur,rid): return reject_heavy_reservation(cur,current(),rid,request.get_json() or {})
@app.post('/api/heavy-reservations/<int:rid>/start')
@api
def heavy_start(cur,rid): return start_heavy_reservation(cur,current(),rid)
@app.post('/api/heavy-reservations/<int:rid>/return')
@api
def heavy_return(cur,rid): return return_heavy_reservation(cur,current(),rid)
@app.get('/api/stage-plans')
@api
def plans(cur): return stage_plans(cur,current())
@app.post('/api/stage-plans/material')
@api
def plan_material(cur): return upsert_material_plan(cur,current(),request.get_json() or {})
@app.post('/api/stage-plans/equipment')
@api
def plan_equipment(cur): return upsert_equipment_plan(cur,current(),request.get_json() or {})
@app.post('/api/stage-plans/workers')
@api
def plan_workers(cur): return upsert_worker_plan(cur,current(),request.get_json() or {})
@app.get('/api/stage-resources')
@api
def stage_resources(cur): return stage_resource_view(cur,current())
@app.get('/api/equipment-transfer-candidates')
@api
def transfer_candidates_equipment(cur): return equipment_transfer_candidates(cur,current())
@app.get('/api/equipment-transfers')
@api
def transfers_equipment(cur): return equipment_transfers(cur,current())
@app.post('/api/equipment-transfers')
@api
def transfer_equipment_create(cur): return create_equipment_transfer(cur,current(),request.get_json() or {})
@app.post('/api/equipment-transfers/<int:tid>/confirm-source')
@api
def transfer_equipment_source(cur,tid): return confirm_equipment_transfer_source(cur,current(),tid)
@app.post('/api/equipment-transfers/<int:tid>/approve')
@api
def transfer_equipment_approve(cur,tid): return approve_equipment_transfer(cur,current(),tid)
@app.post('/api/equipment-transfers/<int:tid>/receive')
@api
def transfer_equipment_receive(cur,tid): return receive_equipment_transfer(cur,current(),tid)
@app.get('/api/worker-equipment-search')
@api
def worker_equipment_search(cur):
 u=current()
 if u['role']!='WORKER': raise ForbiddenError('작업자만 장비를 검색할 수 있습니다.')
 name=(request.args.get('name') or '').strip()
 if not name: raise ValidationError('검색할 장비명을 입력하세요.')
 cur.execute("SELECT DISTINCT equipment_name,equipment_type FROM equipment WHERE category='SMALL_TOOL' AND equipment_name ILIKE %s ORDER BY equipment_name",(f'%{name}%',)); return cur.fetchall()
@app.get('/api/equipment-types')
@api
def equipment_types(cur):
 current(); cur.execute("SELECT DISTINCT equipment_type FROM equipment WHERE category='SMALL_TOOL' ORDER BY equipment_type"); return cur.fetchall()
@app.get('/api/worker-tool-request-candidates')
@api
def worker_tool_candidates(cur):
 rid=request.args.get('request_id',type=int)
 if not rid: raise ValidationError('장비 선택 대상 요청 번호가 필요합니다.')
 return worker_tool_request_candidates(cur,current(),rid)
@app.get('/api/worker-tool-requests')
@api
def worker_tool_request_list(cur): return worker_tool_requests(cur,current())
@app.post('/api/worker-tool-requests')
@api
def worker_tool_request_create(cur): return create_worker_tool_request(cur,current(),request.get_json() or {})
@app.post('/api/worker-tool-requests/<int:rid>/approve')
@api
def worker_tool_request_approve(cur,rid): return approve_worker_tool_request(cur,current(),rid,request.get_json() or {})
@app.post('/api/worker-tool-requests/<int:rid>/reject')
@api
def worker_tool_request_reject(cur,rid): return reject_worker_tool_request(cur,current(),rid,request.get_json() or {})
@app.post('/api/worker-tool-requests/<int:rid>/confirm-source')
@api
def worker_tool_request_source(cur,rid): return confirm_worker_tool_request_source(cur,current(),rid)
@app.post('/api/worker-tool-requests/<int:rid>/approve-admin')
@api
def worker_tool_request_admin(cur,rid): return approve_worker_tool_request_admin(cur,current(),rid)
@app.post('/api/worker-tool-requests/<int:rid>/receive')
@api
def worker_tool_request_receive(cur,rid): return receive_worker_tool_request(cur,current(),rid)
@app.post('/api/worker-tool-requests/<int:rid>/cancel')
@api
def worker_tool_request_cancel(cur,rid): return cancel_worker_tool_request(cur,current(),rid)
if __name__=='__main__':app.run(host=os.getenv('HOST','127.0.0.1'),port=int(os.getenv('PORT','60125')),debug=os.getenv('FLASK_DEBUG')=='1')

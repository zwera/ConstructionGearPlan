-- Construction GearPlan 데모 데이터. schema.sql 적용 후 실행한다.
BEGIN;

INSERT INTO users (username, password_hash, role, full_name, email) VALUES
('admin',      'scrypt:32768:8:1$cS33ltNS0KdCgQw2$e5239e6ca5dd481783b485d13436809abeb01c12f3c8b9ea4edde8cba199b13d2b5eb4073d01858cddf2169c91f7bacfb765ff54950d030b3c73a4054ff713ea', 'ADMIN',        '총 관리자',      'admin@gearplan.local'),
('manager_a1', 'scrypt:32768:8:1$cS33ltNS0KdCgQw2$e5239e6ca5dd481783b485d13436809abeb01c12f3c8b9ea4edde8cba199b13d2b5eb4073d01858cddf2169c91f7bacfb765ff54950d030b3c73a4054ff713ea', 'SITE_MANAGER', 'A현장 소장',    'manager_a1@gearplan.local'),
('manager_a2', 'scrypt:32768:8:1$cS33ltNS0KdCgQw2$e5239e6ca5dd481783b485d13436809abeb01c12f3c8b9ea4edde8cba199b13d2b5eb4073d01858cddf2169c91f7bacfb765ff54950d030b3c73a4054ff713ea', 'SITE_MANAGER', 'A현장 공정 담당','manager_a2@gearplan.local'),
('manager_b1', 'scrypt:32768:8:1$cS33ltNS0KdCgQw2$e5239e6ca5dd481783b485d13436809abeb01c12f3c8b9ea4edde8cba199b13d2b5eb4073d01858cddf2169c91f7bacfb765ff54950d030b3c73a4054ff713ea', 'SITE_MANAGER', 'B현장 소장',    'manager_b1@gearplan.local'),
('worker_a1',  'scrypt:32768:8:1$cS33ltNS0KdCgQw2$e5239e6ca5dd481783b485d13436809abeb01c12f3c8b9ea4edde8cba199b13d2b5eb4073d01858cddf2169c91f7bacfb765ff54950d030b3c73a4054ff713ea', 'WORKER',       '김배관',        'worker_a1@gearplan.local'),
('worker_a2',  'scrypt:32768:8:1$cS33ltNS0KdCgQw2$e5239e6ca5dd481783b485d13436809abeb01c12f3c8b9ea4edde8cba199b13d2b5eb4073d01858cddf2169c91f7bacfb765ff54950d030b3c73a4054ff713ea', 'WORKER',       '이용접',        'worker_a2@gearplan.local'),
('worker_b1',  'scrypt:32768:8:1$cS33ltNS0KdCgQw2$e5239e6ca5dd481783b485d13436809abeb01c12f3c8b9ea4edde8cba199b13d2b5eb4073d01858cddf2169c91f7bacfb765ff54950d030b3c73a4054ff713ea', 'WORKER',       '박덕트',        'worker_b1@gearplan.local'),
('worker_b2',  'scrypt:32768:8:1$cS33ltNS0KdCgQw2$e5239e6ca5dd481783b485d13436809abeb01c12f3c8b9ea4edde8cba199b13d2b5eb4073d01858cddf2169c91f7bacfb765ff54950d030b3c73a4054ff713ea', 'WORKER',       '최설비',        'worker_b2@gearplan.local');

INSERT INTO sites (site_code, site_name, location, planned_start_date, planned_end_date, status) VALUES
('SITE-A', '판교 반도체 배관 공사', '성남시 판교', DATE '2026-12-01', DATE '2027-05-30', 'IN_PROGRESS'),
('SITE-B', '평택 공조 설비 공사', '평택시', DATE '2026-12-07', DATE '2027-06-05', 'IN_PROGRESS');

INSERT INTO site_manager_assignments (site_id, user_id)
SELECT s.site_id, u.user_id FROM (VALUES ('manager_a1','SITE-A'),('manager_a2','SITE-A'),('manager_b1','SITE-B')) x(username,site_code)
JOIN users u ON u.username=x.username JOIN sites s ON s.site_code=x.site_code;

INSERT INTO workers (user_id, site_id, worker_code, worker_name, trade)
SELECT u.user_id,s.site_id,x.worker_code,u.full_name,x.trade FROM (VALUES
('worker_a1','W-A01','SITE-A','배관공'),('worker_a2','W-A02','SITE-A','용접공'),
('worker_b1','W-B01','SITE-B','덕트공'),('worker_b2','W-B02','SITE-B','설비공')) x(username,worker_code,site_code,trade)
JOIN users u ON u.username=x.username JOIN sites s ON s.site_code=x.site_code;

INSERT INTO inventory_locations (location_type, location_name) VALUES ('CENTRAL','중앙 창고');
INSERT INTO inventory_locations (location_type, site_id, location_name)
SELECT 'SITE', site_id, site_code || ' 창고' FROM sites;

WITH schedule(site_code,stage_name,work_type,start_slot,end_slot,progress) AS (VALUES
('SITE-A','스리브 설치','설비 선행',0,0,100),('SITE-A','옥외 배관','배관 설치',30,32,0),('SITE-A','급수·급탕 배관','배관 설치',18,26,65),('SITE-A','오배수 배관','배관 설치',18,26,60),('SITE-A','환기 덕트 설치','덕트 설치',18,26,55),('SITE-A','냉난방기 설치','장비 설치',30,31,0),('SITE-A','자동제어 공사','자동제어',24,29,20),('SITE-A','배관 보온','보온 공사',21,28,30),('SITE-A','위생기구 설치','위생 설비',30,32,0),('SITE-A','장비 설치','장비 설치',24,29,15),('SITE-A','시운전 및 점검','시운전',29,32,0),('SITE-A','준공 준비','준공',33,35,0),
('SITE-B','제조실 급배기 덕트 설치','덕트',0,5,100),('SITE-B','1층 화장실 배관 설치','배관',6,10,75),('SITE-B','소화 배관 설치','소방',8,15,45),('SITE-B','EHP 냉매 배관 설치','공조',10,21,35),('SITE-B','주방 배기 덕트 설치','덕트',16,20,20),('SITE-B','기계실 펌프·물탱크 설치','장비 설치',21,25,10),('SITE-B','가스 소화 설비 배관','소방',22,27,0),('SITE-B','위생기구 설치','위생 설비',30,32,0),('SITE-B','EHP 시운전','시운전',32,35,0)
), dated AS (SELECT *, CASE WHEN site_code='SITE-A' THEN DATE '2026-12-01' ELSE DATE '2026-12-07' END base_date FROM schedule)
INSERT INTO work_stages(site_id,stage_name,work_type,planned_start_date,planned_end_date,status,progress_percent,actual_start_date)
SELECT s.site_id,d.stage_name,d.work_type,(d.base_date + d.start_slot*5)::date,(d.base_date + (d.end_slot+1)*5 - 1)::date,CASE WHEN d.progress=100 THEN 'COMPLETED' WHEN d.progress>0 THEN 'IN_PROGRESS' ELSE 'WAITING' END,d.progress,CASE WHEN d.progress>0 THEN (d.base_date+d.start_slot*5)::date END FROM dated d JOIN sites s ON s.site_code=d.site_code;

INSERT INTO materials (material_code,material_name,unit,category) VALUES
('MAT-PIPE','스테인리스 배관','m','건설자재'),('MAT-DUCT','덕트','m','건설자재'),('MAT-BOLT','고정 볼트','ea','건설자재'),('MAT-WELD','용접봉','box','건설자재'),('MAT-INSUL','배관 보온재','m','건설자재');

INSERT INTO equipment (asset_code,equipment_name,category,equipment_type,current_location_id)
SELECT x.asset_code,x.equipment_name,x.category,x.equipment_type,il.location_id FROM (VALUES
('EQ-LIFT','고소작업대','HEAVY','고소작업대','CENTRAL'),('EQ-CRANE','미니 크레인','HEAVY','크레인','CENTRAL'),('TOOL-CUT','전동 파이프 커터','SMALL_TOOL','절단 공구','SITE-A'),('TOOL-WELD','용접기','SMALL_TOOL','용접 공구','SITE-B'),('TOOL-DRILL','함마드릴','SMALL_TOOL','천공 공구','SITE-B'),('TOOL-GRIND','앵글 그라인더','SMALL_TOOL','연마 공구','CENTRAL')) x(asset_code,equipment_name,category,equipment_type,location_code)
JOIN inventory_locations il ON (x.location_code='CENTRAL' AND il.location_type='CENTRAL') OR (il.location_type='SITE' AND il.site_id=(SELECT site_id FROM sites WHERE site_code=x.location_code));

INSERT INTO stage_material_plans(stage_id,material_id,planned_qty)
SELECT ws.stage_id,m.material_id,x.qty FROM (VALUES ('SITE-A','급수·급탕 배관','MAT-PIPE',100),('SITE-A','급수·급탕 배관','MAT-WELD',20),('SITE-B','제조실 급배기 덕트 설치','MAT-DUCT',160)) x(site_code,stage_name,material_code,qty)
JOIN sites s ON s.site_code=x.site_code JOIN work_stages ws ON ws.site_id=s.site_id AND ws.stage_name=x.stage_name JOIN materials m ON m.material_code=x.material_code;
INSERT INTO stage_worker_plans(stage_id,trade,planned_count)
SELECT ws.stage_id,x.trade,x.qty FROM (VALUES ('SITE-A','급수·급탕 배관','배관공',2),('SITE-A','급수·급탕 배관','용접공',1),('SITE-B','제조실 급배기 덕트 설치','덕트공',2)) x(site_code,stage_name,trade,qty)
JOIN sites s ON s.site_code=x.site_code JOIN work_stages ws ON ws.site_id=s.site_id AND ws.stage_name=x.stage_name;

INSERT INTO inventory_balances(location_id,material_id,quantity)
SELECT il.location_id,m.material_id,x.qty FROM (VALUES
('CENTRAL','MAT-PIPE',300),('CENTRAL','MAT-DUCT',240),('CENTRAL','MAT-WELD',80),('SITE-A','MAT-PIPE',80),('SITE-A','MAT-WELD',12),('SITE-B','MAT-DUCT',90),('SITE-B','MAT-BOLT',150)) x(location_code,material_code,qty)
JOIN materials m ON m.material_code=x.material_code
JOIN inventory_locations il ON (x.location_code='CENTRAL' AND il.location_type='CENTRAL') OR (il.location_type='SITE' AND il.site_id=(SELECT site_id FROM sites WHERE site_code=x.location_code));

INSERT INTO worker_assignments(worker_id,stage_id,start_date,end_date,status,assigned_by)
SELECT w.worker_id,ws.stage_id,DATE '2026-12-01',DATE '2027-06-05','ACTIVE',admin.user_id FROM (VALUES ('worker_a1','SITE-A','급수·급탕 배관'),('worker_a2','SITE-A','급수·급탕 배관'),('worker_b1','SITE-B','제조실 급배기 덕트 설치'),('worker_b2','SITE-B','제조실 급배기 덕트 설치')) x(username,site_code,stage_name)
JOIN users u ON u.username=x.username JOIN workers w ON w.user_id=u.user_id JOIN sites s ON s.site_code=x.site_code JOIN work_stages ws ON ws.site_id=s.site_id AND ws.stage_name=x.stage_name CROSS JOIN (SELECT user_id FROM users WHERE username='admin') admin;

COMMIT;

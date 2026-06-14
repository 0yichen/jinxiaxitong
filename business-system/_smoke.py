import os, sys, re
os.environ['DATABASE'] = os.path.join(os.getcwd(), 'test_verify.db')
sys.path.insert(0, '.')
import app
c = app.app.test_client()
print('routes=', len(list(app.app.url_map.iter_rules())))

r = c.get('/dashboard', follow_redirects=False); print('anon /dashboard ->', r.status_code)
r = c.post('/login', data={'username':'admin','password':'wrong'}, follow_redirects=False); print('wrong pw ->', r.status_code)
r = c.post('/login', data={'username':'admin','password':'admin123'}, follow_redirects=False); print('right pw ->', r.status_code, r.headers.get('Location','')[:60])
r = c.get('/dashboard'); print('auth /dashboard ->', r.status_code, 'len=', len(r.data))
r = c.post('/purchases/new', data={'model':'A100','quantity':5,'unit_price':'200','supplier':'A厂','purchase_date':'2026-06-14','remark':'测试'}, follow_redirects=False); print('new purchase ->', r.status_code)
r = c.post('/sales/new', data={'model':'A100','quantity':3,'unit_price':'350','customer':'客户A','sale_date':'2026-06-14'}, follow_redirects=False); print('new sale ->', r.status_code)
r = c.post('/aftersales/new', data={'model':'A100','customer':'客户A','issue':'屏幕闪','status':'pending','cost':'50','opened_at':'2026-06-14'}, follow_redirects=False); print('new aftersale ->', r.status_code)
r = c.get('/reports/profit?from=2026-06-14&to=2026-06-14'); print('profit ->', r.status_code, 'len=', len(r.data))
body = r.data.decode('utf-8', errors='replace')
print('has 1050:', '1050' in body, 'has 1000:', '1000' in body, 'has 350:', '350' in body, 'has 200:', '200' in body)
print('has 50:', '50' in body, 'has 毛利:', '毛利' in body)
# Anon POST should be rejected
r2 = app.app.test_client()
r2.post('/purchases/new', data={'model':'X','quantity':1,'unit_price':'1','supplier':'x','purchase_date':'2026-06-14'}, follow_redirects=False)
print('anon POST /purchases/new ->', r2.status_code, r2.headers.get('Location','')[:60])

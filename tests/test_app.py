import tempfile, unittest, sqlite3, re
from pathlib import Path
from datetime import date,timedelta
from app import create_app

class PharmacyTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'test.db'
        self.app=create_app({'TESTING':True,'DATABASE':str(self.path),'SECRET_KEY':'test-key'})
        self.client=self.app.test_client();runner=self.app.test_cli_runner()
        r=runner.invoke(args=['create-admin','--username','admin','--password','TestingPass123!']);self.assertEqual(r.exit_code,0,r.output)
        r=runner.invoke(args=['seed-demo']);self.assertEqual(r.exit_code,0,r.output)
    def tearDown(self): self.temp.cleanup()
    def post(self,url,data=None,token=True):
        self.client.get('/login')
        with self.client.session_transaction() as s: csrf=s.get('_csrf')
        return self.client.post(url,data=dict(data or {},**({'_csrf':csrf} if token else {})),follow_redirects=False)
    def login(self,name='admin',password='TestingPass123!'):
        return self.post('/login',{'username':name,'password':password})
    def member(self):
        self.assertEqual(self.post('/register',dict(full_name='Demo Person',username='demo_user',password='MemberPass123',confirm='MemberPass123')).status_code,302)
        self.assertEqual(self.login('demo_user','MemberPass123').status_code,302)
    def query(self,sql,args=()):
        with sqlite3.connect(self.path) as c:return c.execute(sql,args).fetchall()
    def test_admin_pages(self):
        self.assertEqual(self.login().status_code,302)
        for p in ['/','/medicines','/medicines/add','/categories','/calendar','/history','/customers','/orders','/analytics','/tqm','/reports','/settings','/reports/inventory.xlsx']:
            with self.subTest(path=p): self.assertEqual(self.client.get(p).status_code,200)
    def test_inventory(self):
        self.login();data=dict(name='New record',category='Other',quantity='8',price='10.50',expiry_date=(date.today()+timedelta(days=60)).isoformat())
        self.assertEqual(self.post('/medicines/add',data).status_code,302);mid=self.query("SELECT id FROM medicines WHERE name='New record'")[0][0]
        self.assertEqual(self.post('/medicines/add',data).status_code,200)
        self.assertEqual(self.post('/medicines/add',dict(data,quantity='-1')).status_code,200)
        self.assertEqual(self.post(f'/medicines/{mid}/edit',dict(data,quantity='15')).status_code,302)
        self.assertEqual(self.query('SELECT quantity FROM medicines WHERE id=?',(mid,)),[(15,)])
        self.assertEqual(self.post(f'/medicines/{mid}/delete',token=False).status_code,400)
        self.assertEqual(self.post(f'/medicines/{mid}/delete').status_code,302)
        self.assertEqual(self.query('SELECT action FROM stock_history WHERE medicine_id=? ORDER BY id',(mid,)),[('Add',),('Edit',),('Delete',)])
    def test_member_simulation(self):
        self.member();self.assertEqual(self.client.get('/medicines').status_code,403);self.assertEqual(self.client.get('/customers').status_code,403)
        mid,qty=self.query("SELECT id,quantity FROM medicines WHERE name='Demo item 01'")[0]
        self.assertEqual(self.post(f'/simulate/{mid}',{'quantity':'2'}).status_code,302)
        self.assertEqual(self.query('SELECT quantity FROM medicines WHERE id=?',(mid,)),[(qty-2,)])
        self.post(f'/simulate/{mid}',{'quantity':'999'});self.assertEqual(self.query('SELECT COUNT(*) FROM orders'),[(1,)])
        self.assertIn(b'Demo item 01',self.client.get('/orders').data)
        self.post('/feedback',dict(category='Search',rating='2',comment='Example complaint'))
        self.post('/logout');self.login();uid=self.query("SELECT id FROM users WHERE username='demo_user'")[0][0]
        self.assertEqual(self.post(f'/customers/{uid}/toggle').status_code,302);self.post('/logout');self.login('demo_user','MemberPass123');self.assertEqual(self.client.get('/orders').status_code,302)
    def test_tqm(self):
        self.login();self.assertEqual(self.post('/tqm/risk',dict(title='Bad input',s=8,o=3,d=2,action='Validate')).status_code,302)
        self.assertEqual(self.query('SELECT severity*occurrence*detection FROM risks'),[(48,)])
        self.assertEqual(self.post('/tqm/pdca',dict(title='Search time',baseline='60s',target='30s by next month',owner='Demo team')).status_code,302)
        pid=self.query('SELECT id FROM improvements')[0][0];self.post(f'/tqm/pdca/{pid}',dict(stage='Do'));self.assertEqual(self.query('SELECT stage FROM improvements'),[('Do',)])
        self.assertIn(b'Bad input',self.client.get('/tqm').data)

if __name__=='__main__': unittest.main()

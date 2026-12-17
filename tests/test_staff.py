"""Integration tests for the staff and About upgrade. Uses a temporary database."""
import unittest, tempfile, sqlite3
from pathlib import Path
from app import create_app

class StaffTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'test.db'
        self.app=create_app({'TESTING':True,'DATABASE':str(self.db),'SECRET_KEY':'test-only'})
        self.client=self.app.test_client()
        runner=self.app.test_cli_runner()
        self.assertEqual(runner.invoke(args=['create-admin','--username','admin','--password','TestPassword123!']).exit_code,0)
        self.assertEqual(runner.invoke(args=['seed-demo']).exit_code,0)
        self.profile=dict(staff_code='PH-001',full_name='Demo Staff One',role='Pharmacist',branch='Demo North',responsibility='Inventory records')
    def post(self,path,data=None,csrf=True):
        self.client.get('/login')
        with self.client.session_transaction() as session: token=session.get('_csrf')
        return self.client.post(path,data={**(data or {}),**({'_csrf':token} if csrf else {})})
    def query(self,sql,args=()):
        with sqlite3.connect(self.db) as c:return c.execute(sql,args).fetchall()
    def admin(self):
        self.assertEqual(self.post('/login',{'username':'admin','password':'TestPassword123!'}).status_code,302)
    def member(self):
        self.post('/register',{'full_name':'Demo Customer','username':'demo_member','password':'DemoPassword123','confirm':'DemoPassword123'})
        self.post('/login',{'username':'demo_member','password':'DemoPassword123'})
    def test_access_and_profiles(self):
        self.assertEqual(self.client.get('/about').status_code,200)
        self.assertEqual(self.client.get('/staff').status_code,302)
        self.member();self.assertEqual(self.client.get('/staff').status_code,403)
        self.assertEqual(self.post('/staff/add',self.profile).status_code,403)
        self.post('/logout');self.admin()
        self.assertEqual(self.client.get('/staff').status_code,200)
        self.assertEqual(self.client.get('/staff/add').status_code,200)
        self.assertEqual(self.post('/staff/add',self.profile,False).status_code,400)
        self.assertEqual(self.post('/staff/add',self.profile).status_code,302)
        self.assertEqual(self.post('/staff/add',self.profile).status_code,200)
        self.assertEqual(self.query('SELECT COUNT(*) FROM staff_profiles'),[(1,)])
        sid=self.query('SELECT id FROM staff_profiles')[0][0]
        self.assertEqual(self.post(f'/staff/{sid}/edit',dict(self.profile,branch='Demo South')).status_code,302)
        self.assertIn(b'Demo Staff One',self.client.get('/staff?branch=Demo+South').data)
        self.assertNotIn(b'Demo Staff One',self.client.get('/staff?branch=NoMatch').data.split(b'Recent staff activity')[0])
        self.assertEqual(self.post(f'/staff/{sid}/toggle').status_code,302)
        self.assertEqual(self.query('SELECT active FROM staff_profiles'),[(0,)])
        self.assertEqual(self.client.get(f'/staff/{sid}/activity').status_code,200)
    def test_simulation_attribution(self):
        self.member();mid=self.query("SELECT id FROM medicines WHERE name='Demo item 01'")[0][0]
        self.post(f'/simulate/{mid}',{'quantity':'2'}); oid=self.query('SELECT id FROM orders')[0][0]
        quantity=self.query('SELECT quantity FROM medicines WHERE id=?',(mid,))
        self.post('/logout');self.admin();self.post('/staff/add',self.profile)
        sid=self.query('SELECT id FROM staff_profiles')[0][0]
        self.post('/staff/assign',{'staff_id':sid,'order_id':oid})
        self.post('/staff/assign',{'staff_id':sid,'order_id':oid})
        self.assertEqual(self.query('SELECT staff_id,branch FROM staff_order_assignments'),[(sid,'Demo North')])
        self.assertEqual(self.query('SELECT quantity FROM medicines WHERE id=?',(mid,)),quantity)
        self.post(f'/staff/{sid}/edit',dict(self.profile,branch='Demo South'))
        self.assertEqual(self.query('SELECT branch FROM staff_order_assignments'),[('Demo North',)])
        self.assertIn(b'Demo North',self.client.get(f'/staff/{sid}/activity').data)
        self.assertIn(b'1 orders',self.client.get('/staff').data)
if __name__=='__main__': unittest.main()

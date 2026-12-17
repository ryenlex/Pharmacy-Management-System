"""Integration checks. Run with python -m unittest discover -s tests -v."""
import sqlite3, tempfile, unittest
from pathlib import Path
from app import create_app

class RegistrationTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.db=Path(tmp.name)/'test.db'
        self.app=create_app(dict(TESTING=True,DATABASE=str(self.db),SECRET_KEY='test-key'))
        self.client=self.app.test_client()
        self.assertEqual(self.app.test_cli_runner().invoke(args=['create-admin','--username','admin','--password','TestPassword123!']).exit_code,0)
    def post(self,path,data=None,csrf=True):
        self.client.get('/login')
        with self.client.session_transaction() as session: token=session.get('_csrf')
        return self.client.post(path,data={**(data or {}),**({'_csrf':token} if csrf else {})})
    def query(self,sql,args=()):
        with sqlite3.connect(self.db) as c: return c.execute(sql,args).fetchall()
    def register(self,kind='pharmacist',username='demo_employee',code='PH-001',**extra):
        return self.post('/register',dict(account_type=kind,username=username,staff_code=code,full_name='Demo Employee',branch='Demo Main',password='DemoPassword123',confirm='DemoPassword123',**extra))
    def login(self,name='admin',password='TestPassword123!'):
        return self.post('/login',dict(username=name,password=password))
    def logout(self): self.post('/logout')
    def uid(self,name='demo_employee'): return self.query('SELECT id FROM users WHERE username=?',(name,))[0][0]
    def test_approval_and_revocation(self):
        self.assertEqual(self.register().status_code,302)
        uid=self.uid();self.assertEqual(self.query('SELECT active FROM users WHERE id=?',(uid,)),[(0,)])
        self.assertIn(b'awaiting administrator approval',self.login('demo_employee','DemoPassword123').data)
        self.assertEqual(self.client.get('/employee').status_code,302)
        self.login(); self.assertIn(b'Demo Employee',self.client.get('/staff/registrations').data)
        self.assertNotIn(b'demo_employee',self.client.get('/customers').data)
        self.assertEqual(self.post(f'/customers/{uid}/toggle').status_code,404)
        self.assertEqual(self.post(f'/staff/registrations/{uid}/review',{'decision':'approve'},False).status_code,400)
        self.assertEqual(self.post(f'/staff/registrations/{uid}/review',{'decision':'approve'}).status_code,302)
        self.assertEqual(self.query('SELECT status FROM employee_accounts'),[('approved',)])
        sid=self.query('SELECT staff_id FROM employee_accounts')[0][0]
        self.assertEqual(self.query('SELECT role FROM staff_profiles WHERE id=?',(sid,)),[('Pharmacist',)])
        self.post(f'/staff/registrations/{uid}/review',{'decision':'approve'})
        self.assertEqual(self.query('SELECT COUNT(*) FROM staff_profiles'),[(1,)])
        self.logout(); self.assertEqual(self.login('demo_employee','DemoPassword123').status_code,302)
        self.assertIn(b'Demo Employee',self.client.get('/employee').data)
        for path in ['/staff','/staff/registrations','/medicines','/customers','/orders','/analytics','/tqm']:
            self.assertEqual(self.client.get(path).status_code,403,path)
        self.assertEqual(self.post(f'/staff/registrations/{uid}/review',{'decision':'approve'}).status_code,403)
        self.assertEqual(self.post('/simulate/1',{'quantity':'1'}).status_code,403)
        self.logout();self.login();self.post(f'/staff/{sid}/toggle');self.logout()
        self.assertIn(b'inactive',self.login('demo_employee','DemoPassword123').data)
    def test_rejection_and_invalid_role(self):
        self.assertEqual(self.register('admin').status_code,200)
        self.assertEqual(self.query('SELECT COUNT(*) FROM employee_accounts'),[(0,)])
        self.assertEqual(self.register('staff').status_code,302); uid=self.uid()
        self.login();self.post(f'/staff/registrations/{uid}/review',{'decision':'reject'});self.logout()
        self.assertIn(b'declined',self.login('demo_employee','DemoPassword123').data)
        self.assertEqual(self.query('SELECT COUNT(*) FROM staff_profiles'),[(0,)])
    def test_link_existing_and_customer(self):
        self.login();self.post('/staff/add',dict(staff_code='PH-001',full_name='Demo Employee',role='Pharmacist',branch='Demo Main',responsibility='Demo'))
        self.logout();self.register();uid=self.uid();self.login()
        self.post(f'/staff/registrations/{uid}/review',{'decision':'approve'})
        self.assertEqual(self.query('SELECT status FROM employee_accounts'),[('pending',)])
        self.post(f'/staff/registrations/{uid}/review',{'decision':'approve','link_existing':'yes'})
        self.assertEqual(self.query('SELECT status FROM employee_accounts'),[('approved',)])
        self.assertEqual(self.query('SELECT COUNT(*) FROM staff_profiles'),[(1,)])
        self.logout();self.register('customer','demo_customer','');self.assertEqual(self.login('demo_customer','DemoPassword123').status_code,302)
        self.assertEqual(self.client.get('/employee').status_code,403)
        self.assertEqual(self.client.get('/orders').status_code,200)

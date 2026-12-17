"""Flask integration checks. Run in VS Code after installing requirements.
Not executed in the build environment (Flask dependency unavailable).
"""
import unittest, tempfile, sqlite3
from pathlib import Path
from app import create_app

class ReviewWebTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'test.db';self.app=create_app(dict(TESTING=True,DATABASE=str(self.db),SECRET_KEY='test-only'))
        self.client=self.app.test_client();runner=self.app.test_cli_runner()
        r=runner.invoke(args=['create-admin','--username','rv_admin','--password','DemoPassword123!']);self.assertEqual(r.exit_code,0,r.output)
        r=runner.invoke(args=['review-demo']);self.assertEqual(r.exit_code,0,r.output)
        self.credentials={line.split(': ',1)[0]:line.split(': ',1)[1] for line in r.output.splitlines() if line.startswith('rv_demo_') and ': ' in line}
    def get(self,path):return self.client.get(path)
    def post(self,path,params):
        self.get('/login')
        with self.client.session_transaction() as s:token=s['_csrf']
        return self.client.post(path,data={'_csrf':token,**params})
    def login(self,role):
        self.post('/logout',{})
        name='rv_admin' if role=='admin' else 'rv_demo_'+role
        pw='DemoPassword123!' if role=='admin' else self.credentials[name]
        self.assertEqual(self.post('/login',{'username':name,'password':pw}).status_code,302)
    def test_all_role_pages(self):
        from review.core import SECTIONS,ROLES
        for role in ROLES:
            self.login(role)
            for section,roles in SECTIONS.items():
                self.assertEqual(self.get('/review/'+section).status_code,200 if role in roles else 403,(role,section))
    def test_role_check_and_csrf(self):
        self.login('customer')
        self.assertEqual(self.post('/review/action/po_approve',{'id':1,'token':'a'*20}).status_code,403)
        self.assertEqual(self.client.post('/review/action/request',data={'token':'a'*20}).status_code,400)
        self.assertEqual(self.get('/review/evidence.csv').status_code,403)
    def test_command_and_report(self):
        self.login('inventory')
        response=self.post('/review/action/po_create',{'reference':'WEB-01','product_id':1,'supplier_id':1,'quantity':2,'token':'a'*24});self.assertEqual(response.status_code,302)
        with sqlite3.connect(self.db) as c:self.assertEqual(c.execute('SELECT status FROM rv_po').fetchone()[0],'Pending')
        self.login('admin');self.assertIn(b'WEB-01',self.get('/review/purchase').data)
        self.assertEqual(self.get('/review/evidence.csv').status_code,200)
        self.assertEqual(self.get('/review/design').status_code,200)
if __name__=='__main__':unittest.main()

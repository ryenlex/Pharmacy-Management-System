"""Actual SQLite integration tests; no Flask required. All data is fictional."""
import sqlite3, tempfile, unittest, secrets
from pathlib import Path
from datetime import date,timedelta
from review import core

class ReviewWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'test.db'; self.c=core.connect(self.path); self.addCleanup(self.c.close)
        self.c.executescript('''CREATE TABLE users(id INTEGER PRIMARY KEY, role TEXT, active INTEGER, username TEXT);
        CREATE TABLE staff_profiles(id INTEGER PRIMARY KEY,active INTEGER);
        CREATE TABLE employee_accounts(user_id INTEGER PRIMARY KEY,account_type TEXT,status TEXT,staff_id INTEGER);''')
        self.c.executescript(core.SCHEMA)
        self.ids={r:i for i,r in enumerate(core.ROLES,1)}; self.ids.update(customer2=8,supplier2=9,delivery2=10,unapproved=11)
        with self.c:
            for r,i in self.ids.items():
                self.c.execute('INSERT INTO users VALUES(?,?,?,?)',(i,'admin' if r=='admin' else 'member',int(r!='unapproved'),r))
                if r not in ('admin','customer','customer2'):
                    self.c.execute('INSERT INTO staff_profiles VALUES(?,1)',(i,));self.c.execute('INSERT INTO employee_accounts VALUES(?,?,?,?)',(i,'pharmacist' if r=='pharmacist' else 'staff','pending' if r=='unapproved' else 'approved',i))
                    base=r.rstrip('2')
                    if base in core.ASSIGNABLE:self.c.execute('INSERT INTO rv_roles VALUES(?,?)',(i,base))
        self.call('admin','product_add',code='P-A',name='Training item A',price=12,reorder=5,verification=1,restricted=0)
        self.call('admin','supplier_add',code='S-A',name='Demo supplier A',user_id=self.ids['supplier'])
        self.seq=0
    def call(self,actor_role,action,token=None,**data): return core.execute(self.c,self.ids[actor_role],action,data,token or secrets.token_urlsafe(24))
    def get(self,q,args=()):return core.scalar(self.c,q,args)
    def blocked(self,role,action,**data):
        with self.assertRaises(core.RuleError): self.call(role,action,**data)
    def po(self,qty=10):
        self.seq+=1; self.call('inventory','po_create',reference=f'PO-{self.seq}',supplier_id=1,product_id=1,quantity=qty)
        i=self.get('SELECT MAX(id) FROM rv_po'); self.call('admin','po_approve',id=i);self.call('supplier','po_ack',id=i);return i
    def receipt(self,qty=10,days=90,condition='Pass'):
        i=self.po(qty);self.call('inventory','receive',id=i,reference=f'GRN-{i}',batch=f'B-{i}',quantity=qty,expiry=(date.today()+timedelta(days=days)).isoformat(),condition=condition);return self.get('SELECT MAX(id) FROM rv_batches')
    def req(self,qty=4,role='customer'):
        self.seq+=1;self.call(role,'request',reference=f'REQ-{self.seq}',product_id=1,quantity=qty,training_token='DEMO-VERIFIED');return self.get('SELECT MAX(id) FROM rv_requests')
    def verify(self,i):self.call('pharmacist','verify',id=i,decision='Verified',reason='Fictional checklist passed')
    def test_01_end_to_end_fefo_and_refund(self):
        late=self.receipt(8,120);early=self.receipt(3,30);i=self.req(5);self.verify(i);self.call('pharmacist','allocate',id=i)
        self.assertEqual([tuple(r) for r in self.c.execute('SELECT batch_id,quantity FROM rv_allocations ORDER BY id')],[(early,3),(late,2)])
        self.assertEqual(self.get('SELECT SUM(quantity) FROM rv_batches'),6)
        self.call('cashier','bill',id=i);self.assertEqual(self.get('SELECT total FROM rv_bills'),60)
        self.call('cashier','pay',id=i,amount=60);self.call('cashier','assign_delivery',id=i,agent_id=self.ids['delivery']);self.call('delivery','deliver',id=i)
        self.call('customer','return_request',id=i,reason='Demo return');self.call('cashier','settle_return',id=i)
        self.assertEqual(self.get('SELECT status FROM rv_requests'),'Returned');self.assertEqual(self.get('SELECT amount FROM rv_returns'),60)
        self.assertEqual(self.get('SELECT SUM(quantity) FROM rv_batches'),6); self.assertEqual(self.get('SELECT SUM(delta) FROM rv_movements'),6)
        self.assertEqual(self.c.execute('PRAGMA foreign_key_check').fetchall(),[])
    def test_02_duplicate_reference_and_replay(self):
        i=self.po(); data=dict(id=i,reference='GRN-X',batch='B-X',quantity=10,expiry=(date.today()+timedelta(days=30)).isoformat(),condition='Pass');tok=secrets.token_urlsafe(24)
        self.call('inventory','receive',token=tok,**data); self.blocked('inventory','receive',token=tok,**data); self.blocked('inventory','receive',**data)
        self.assertEqual(self.get('SELECT COUNT(*) FROM rv_grn'),1);self.assertEqual(self.get('SELECT SUM(quantity) FROM rv_batches'),10)
    def test_03_mismatch_and_expired_receipt(self):
        i=self.po(); d=dict(id=i,reference='GRN-X',batch='B-X',condition='Pass')
        self.blocked('inventory','receive',**d,quantity=11,expiry=(date.today()+timedelta(days=30)).isoformat())
        self.blocked('inventory','receive',**d,quantity=10,expiry=(date.today()-timedelta(days=1)).isoformat())
        self.assertEqual(self.get('SELECT COUNT(*) FROM rv_grn'),0);self.assertEqual(self.get('SELECT status FROM rv_po'),'Acknowledged')
    def test_04_held_and_expired_stock_excluded(self):
        held=self.receipt(20,30,'Hold');expired=self.receipt(10,10);ok=self.receipt(3,80)
        # Test fixture models passage of time; not a website stock mutation.
        with self.c:self.c.execute('UPDATE rv_batches SET expiry=? WHERE id=?',((date.today()-timedelta(days=1)).isoformat(),expired))
        i=self.req(4);self.verify(i);self.blocked('pharmacist','allocate',id=i)
        self.assertEqual(self.get('SELECT SUM(quantity) FROM rv_batches'),33); self.assertEqual(self.get('SELECT COUNT(*) FROM rv_allocations'),0)
        j=self.req(3);self.verify(j);self.call('pharmacist','allocate',id=j);self.assertEqual(self.get('SELECT batch_id FROM rv_allocations'),ok)
    def test_05_no_role_escalation_or_cross_scope(self):
        i=self.po();self.blocked('customer','po_approve',id=i);self.blocked('supplier2','po_ack',id=i);self.blocked('unapproved','product_add',code='BAD',name='Training item X',price=1,reorder=1,verification=0,restricted=0)
        r=self.req();self.blocked('customer2','cancel_request',id=r,reason='Not mine');self.blocked('cashier','verify',id=r,decision='Verified',reason='Not my role')
        self.assertEqual(self.get('SELECT status FROM rv_requests'),'Pending')
    def test_06_verification_and_restricted_item(self):
        self.blocked('customer','request',reference='REQ-X',product_id=1,quantity=1,training_token='DEMO-NONE')
        self.call('admin','product_add',code='LOCKED',name='Training item locked',price=0,reorder=0,verification=1,restricted=1)
        self.blocked('customer','request',reference='REQ-Y',product_id=2,quantity=1,training_token='DEMO-VERIFIED')
        self.blocked('inventory','po_create',reference='PO-L',supplier_id=1,product_id=2,quantity=1)
        i=self.req();self.blocked('pharmacist','allocate',id=i);self.assertEqual(self.get('SELECT COUNT(*) FROM rv_allocations'),0)
    def test_07_billing_payment_delivery_guards(self):
        self.receipt();i=self.req();self.verify(i);self.blocked('cashier','bill',id=i);self.call('pharmacist','allocate',id=i);self.call('cashier','bill',id=i);self.blocked('cashier','bill',id=i);self.blocked('cashier','pay',id=i,amount=99);self.call('cashier','pay',id=i,amount=48);self.blocked('cashier','pay',id=i,amount=48)
        self.call('cashier','assign_delivery',id=i,agent_id=self.ids['delivery']);self.blocked('delivery2','deliver',id=i);self.call('delivery','deliver',id=i)
        self.assertEqual(self.get('SELECT COUNT(*) FROM rv_payments'),1)
    def test_08_reconciliation_and_hold(self):
        i=self.receipt();self.call('inventory','count',id=i,quantity=9,reason='Training count');self.blocked('inventory','adjust',id=i,quantity=9,reason='No authority');self.blocked('admin','adjust',id=i,quantity=9,reason='');self.call('admin','adjust',id=i,quantity=9,reason='Training count discrepancy');self.call('inventory','count',id=i,quantity=9,reason='Repeat count');self.call('inventory','condition',id=i,condition='Hold',reason='Demo exception');self.blocked('inventory','condition',id=i,condition='Pass',reason='No release')
        m=core.metrics(self.c);self.assertEqual(m['counts'],2);self.assertEqual(m['accurate_counts'],1);self.assertEqual(m['held_units'],9);self.assertEqual(self.get('SELECT SUM(delta) FROM rv_movements'),9)
    def test_09_maintenance_and_access_revocation(self):
        self.call('admin','maintenance',enabled=1);self.blocked('inventory','po_create',reference='PO-M',supplier_id=1,product_id=1,quantity=1);self.call('admin','maintenance',enabled=0);self.call('admin','assign_role',user_id=self.ids['inventory'],role='none');self.blocked('inventory','po_create',reference='PO-M',supplier_id=1,product_id=1,quantity=1);self.call('admin','assign_role',user_id=self.ids['inventory'],role='inventory');self.po()
    def test_10_master_validation_and_archive(self):
        self.blocked('admin','product_add',code='P-A',name='Training item duplicate',price=1,reorder=1,verification=0,restricted=0);self.blocked('admin','product_add',code='P-B',name='Training item invalid',price=-1,reorder=1,verification=0,restricted=0)
        self.call('inventory','product_edit',id=1,code='P-A',name='Training item A updated',price=15,reorder=6,verification=1,restricted=0);self.assertEqual(self.get('SELECT price FROM rv_products'),15)
        self.call('admin','product_archive',id=1);self.assertEqual(self.get('SELECT active FROM rv_products'),0);self.blocked('inventory','po_create',reference='PO-A',supplier_id=1,product_id=1,quantity=1)
    def test_11_cancel_and_audit(self):
        i=self.po();self.call('admin','po_cancel',id=i,reason='Demo cancellation');self.blocked('inventory','receive',id=i,reference='G-X',batch='B-X',quantity=10,expiry=(date.today()+timedelta(days=30)).isoformat(),condition='Pass');r=self.req();self.call('customer','cancel_request',id=r,reason='Demo cancelled');self.assertEqual(self.get('SELECT status FROM rv_requests'),'Cancelled');self.assertGreaterEqual(core.metrics(self.c)['blocked'],1)
    def test_14_snapshot_price_and_cancel_paid(self):
        self.receipt(10);i=self.req(4);self.verify(i);self.call('pharmacist','allocate',id=i)
        self.call('admin','product_edit',id=1,code='P-A',name='Training item A',price=99,reorder=5,verification=1,restricted=0)
        self.call('cashier','bill',id=i);self.assertEqual(self.get('SELECT total FROM rv_bills'),48)
        self.call('cashier','pay',id=i,amount=48);self.call('admin','cancel_request',id=i,reason='Training reversal')
        self.assertEqual(self.get('SELECT status FROM rv_requests'),'Cancelled');self.assertEqual(self.get('SELECT SUM(quantity) FROM rv_batches'),10);self.assertEqual(self.get('SELECT amount FROM rv_returns'),48)
        self.blocked('admin','cancel_request',id=i,reason='Repeated reversal')
    def test_15_hold_after_allocation(self):
        b=self.receipt();i=self.req();self.verify(i);self.call('pharmacist','allocate',id=i);self.call('inventory','condition',id=b,condition='Hold',reason='Demo exception');self.blocked('cashier','bill',id=i);self.call('admin','cancel_request',id=i,reason='Demo hold reversal');self.assertEqual(self.get('SELECT quantity FROM rv_batches'),10);self.assertEqual(core.metrics(self.c)['eligible_units'],0)
    def test_12_backup_and_integrity(self):
        self.receipt();target=self.path.parent/'backup.db'
        with sqlite3.connect(target) as dest:self.c.backup(dest);self.assertEqual(dest.execute('SELECT SUM(quantity) FROM rv_batches').fetchone()[0],10);self.assertEqual(dest.execute('PRAGMA integrity_check').fetchone()[0],'ok')
    def test_13_pdca_and_live_counts(self):
        for stage in ('Plan','Do','Check','Act'):self.call('admin','pdca_note',stage=stage,note='Training trial evidence')
        self.blocked('customer','request',reference='BAD',product_id=1,quantity=0,training_token='DEMO-VERIFIED');m=core.metrics(self.c);self.assertEqual(m['blocked'],1);self.assertEqual(m['actions'],7);self.assertEqual(self.get('SELECT COUNT(*) FROM rv_pdca'),4)
if __name__=='__main__':unittest.main()

"""Run isolated fictional cases, export actual observations. Never touches live DB."""
import sys, json, csv, unittest, io, secrets
from pathlib import Path
from datetime import date,timedelta
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
from test_review_core import ReviewWorkflowTests
from review import core

def main():
    docs=ROOT/'docs';docs.mkdir(exist_ok=True)
    stream=io.StringIO();suite=unittest.defaultTestLoader.loadTestsFromTestCase(ReviewWorkflowTests);res=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    (docs/'test_results.txt').write_text(stream.getvalue(),encoding='utf-8')
    if not res.wasSuccessful(): raise SystemExit(stream.getvalue())
    t=ReviewWorkflowTests();t.setUp()
    try:
        # Demonstrate the same deliberately invalid event sequences against a minimal
        # in-memory unguarded reference and actual guarded commands in a fresh fixture.
        # The reference is a teaching model, NOT a measurement of the older website.
        c=t.c; t.call('admin','pdca_note',stage='Plan',note='Compare invalid action acceptance in unguarded reference and guarded training workflow. Target: block all six selected invalid cases.')
        later=t.receipt(8,120); earlier=t.receipt(3,30); q=t.req(5)
        t.call('admin','pdca_note',stage='Do',note='Apply permission, state, amount, duplicate and stock constraints.')
        # Reference deliberately accepts any requested event; separate actual list.
        cases=[('Unauthorized approval','customer','po_approve',{'id':1}),('Duplicate receipt','inventory','receive',{'id':1,'reference':'GRN-X','batch':'B-X','quantity':8,'expiry':(date.today()+timedelta(days=30)).isoformat(),'condition':'Pass'}),('Missing verification token','customer','request',{'reference':'MISSING','product_id':1,'quantity':1,'training_token':'DEMO-NONE'}),('Out-of-sequence bill','cashier','bill',{'id':q}),('Negative request','customer','request',{'reference':'NEG','product_id':1,'quantity':-1,'training_token':'DEMO-VERIFIED'})]
        # Additional state case: correct token, but impossible number of eligible units.
        excess=t.req(100);t.verify(excess);cases.append(('Insufficient stock','pharmacist','allocate',{'id':excess}))
        before=[]; after=[]
        unguarded=[]
        for label,role,action,args in cases:
            # Explicit control-disabled model: recording event without checking it.
            unguarded.append({'event':label,'action':action,'payload':args});before.append('Accepted' if unguarded[-1]['event']==label else 'Blocked')
            try: t.call(role,action,**args); result='Accepted'
            except core.RuleError: result='Blocked'
            after.append(result)
        t.verify(q);t.call('pharmacist','allocate',id=q);t.call('cashier','bill',id=q);t.call('cashier','pay',id=q,amount=60);t.call('cashier','assign_delivery',id=q,agent_id=t.ids['delivery']);t.call('delivery','deliver',id=q);t.call('customer','return_request',id=q,reason='Demo return');t.call('cashier','settle_return',id=q)
        t.call('inventory','count',id=later,quantity=5,reason='Training count discrepancy');t.call('admin','adjust',id=later,quantity=5,reason='Verified training count');t.call('inventory','count',id=later,quantity=5,reason='Repeat training count')
        n=sum(x=='Blocked' for x in after); t.call('admin','pdca_note',stage='Check',note=f'{n} of {len(cases)} selected invalid commands blocked in the guarded model. Not a live pharmacy KPI.')
        t.call('admin','pdca_note',stage='Act',note='Retain controls; rerun regression suite when roles or transaction logic change. Collect usability measurements with consenting reviewers separately.')
        evidence={'source':'Executed isolated SQLite training trial; unguarded reference deliberately records without validation, not an observed legacy baseline.','tests_run':res.testsRun,'failures':len(res.failures),'errors':len(res.errors),'skipped':len(res.skipped),'comparison':[{'case':case[0],'unguarded_reference':b,'guarded':a} for case,b,a in zip(cases,before,after)],'scenario':{'received_units':11,'allocated_units':5,'stock_before_count_correction':6,'stock_after_count_correction':core.scalar(c,'SELECT SUM(quantity) FROM rv_batches'),'bill_points':core.scalar(c,'SELECT total FROM rv_bills WHERE request_id=?',(q,)),'refund_points':core.scalar(c,'SELECT amount FROM rv_returns WHERE request_id=?',(q,)),'status':core.scalar(c,'SELECT status FROM rv_requests WHERE id=?',(q,)),'allocation':[dict(r) for r in c.execute('SELECT a.quantity,b.code,b.expiry FROM rv_allocations a JOIN rv_batches b ON b.id=a.batch_id WHERE request_id=? ORDER BY a.id',(q,))]},'metrics':core.metrics(c),'foreign_key_violations':len(c.execute('PRAGMA foreign_key_check').fetchall())}
        (docs/'trial_evidence.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
        for fname,sql in [('trial_audit.csv','SELECT * FROM rv_audit ORDER BY id'),('trial_stock_ledger.csv','SELECT * FROM rv_movements ORDER BY id'),('trial_pdca.csv','SELECT * FROM rv_pdca ORDER BY id')]:
            cur=c.execute(sql)
            with (docs/fname).open('w',newline='',encoding='utf-8') as f:
                writer=csv.writer(f);writer.writerow([i[0] for i in cur.description]);writer.writerows(cur.fetchall())
        print(json.dumps(evidence,indent=2))
    finally:t.doCleanups()
if __name__=='__main__':main()

"""Transactional academic workflow. All stock is fictional training material.
No clinical decision, purchase, payment, shipping, or real dispensing service.
"""
import sqlite3, re, time
from datetime import date, datetime, timezone

ROLES=('admin','pharmacist','cashier','inventory','supplier','customer','delivery')
ASSIGNABLE=('cashier','inventory','supplier','delivery')
SECTIONS={'overview':ROLES,'master':('admin','inventory'),'purchase':('admin','inventory','supplier'),'inventory':('admin','inventory','pharmacist'),'requests':('admin','pharmacist','customer'),'billing':('admin','cashier','customer','delivery'),'quality':('admin',),'access':('admin',)}
PERMS={'product_add':('admin','inventory'),'product_edit':('admin','inventory'),'product_archive':('admin',),'supplier_add':('admin','inventory'),'supplier_edit':('admin','inventory'),'supplier_archive':('admin',),'po_create':('inventory','admin'),'po_approve':('admin',),'po_ack':('supplier','admin'),'po_cancel':('admin',),'receive':('inventory','admin'),'adjust':('inventory','admin'),'count':('inventory','admin'),'condition':('inventory','admin'),'request':('customer',),'verify':('pharmacist','admin'),'allocate':('pharmacist','admin'),'cancel_request':('customer','admin','pharmacist'),'bill':('cashier','admin'),'pay':('cashier','admin'),'assign_delivery':('admin','cashier'),'deliver':('delivery','admin'),'return_request':('customer',),'settle_return':('cashier','admin'),'assign_role':('admin',),'maintenance':('admin',),'pdca_note':('admin',)}
SCHEMA='''
CREATE TABLE IF NOT EXISTS rv_roles(user_id INTEGER PRIMARY KEY REFERENCES users(id), role TEXT NOT NULL CHECK(role IN ('cashier','inventory','supplier','delivery')));
CREATE TABLE IF NOT EXISTS rv_products(id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL COLLATE NOCASE, name TEXT NOT NULL, price INTEGER NOT NULL CHECK(price>=0), reorder INTEGER NOT NULL CHECK(reorder>=0), verification INTEGER NOT NULL CHECK(verification IN(0,1)), restricted INTEGER NOT NULL CHECK(restricted IN(0,1)), active INTEGER NOT NULL DEFAULT 1 CHECK(active IN(0,1)));
CREATE TABLE IF NOT EXISTS rv_suppliers(id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL COLLATE NOCASE, name TEXT NOT NULL, user_id INTEGER UNIQUE REFERENCES users(id), active INTEGER NOT NULL DEFAULT 1 CHECK(active IN(0,1)));
CREATE TABLE IF NOT EXISTS rv_po(id INTEGER PRIMARY KEY, reference TEXT UNIQUE NOT NULL, supplier_id INTEGER NOT NULL REFERENCES rv_suppliers(id), product_id INTEGER NOT NULL REFERENCES rv_products(id), quantity INTEGER NOT NULL CHECK(quantity>0), status TEXT NOT NULL CHECK(status IN('Pending','Approved','Acknowledged','Received','Cancelled')), created_by INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL, approved_by INTEGER REFERENCES users(id));
CREATE TABLE IF NOT EXISTS rv_grn(id INTEGER PRIMARY KEY, po_id INTEGER UNIQUE NOT NULL REFERENCES rv_po(id), reference TEXT UNIQUE NOT NULL, received_by INTEGER NOT NULL REFERENCES users(id), received_at TEXT NOT NULL, condition TEXT NOT NULL CHECK(condition IN('Pass','Hold')));
CREATE TABLE IF NOT EXISTS rv_batches(id INTEGER PRIMARY KEY, grn_id INTEGER UNIQUE NOT NULL REFERENCES rv_grn(id), product_id INTEGER NOT NULL REFERENCES rv_products(id), code TEXT NOT NULL, expiry TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity>=0), hold INTEGER NOT NULL CHECK(hold IN(0,1)), UNIQUE(product_id,code));
CREATE TABLE IF NOT EXISTS rv_requests(id INTEGER PRIMARY KEY, reference TEXT UNIQUE NOT NULL, customer_id INTEGER NOT NULL REFERENCES users(id), product_id INTEGER NOT NULL REFERENCES rv_products(id), quantity INTEGER NOT NULL CHECK(quantity>0), unit_points INTEGER NOT NULL CHECK(unit_points>=0), token TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN('Pending','Verified','Rejected','Allocated','Billed','Paid','Delivered','Return pending','Returned','Cancelled')), created_at TEXT NOT NULL, verified_by INTEGER REFERENCES users(id), verified_at TEXT, allocated_by INTEGER REFERENCES users(id), allocated_at TEXT, note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS rv_allocations(id INTEGER PRIMARY KEY, request_id INTEGER NOT NULL REFERENCES rv_requests(id), batch_id INTEGER NOT NULL REFERENCES rv_batches(id), quantity INTEGER NOT NULL CHECK(quantity>0), UNIQUE(request_id,batch_id));
CREATE TABLE IF NOT EXISTS rv_bills(id INTEGER PRIMARY KEY, request_id INTEGER UNIQUE NOT NULL REFERENCES rv_requests(id), total INTEGER NOT NULL CHECK(total>=0), cashier_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rv_payments(id INTEGER PRIMARY KEY, bill_id INTEGER UNIQUE NOT NULL REFERENCES rv_bills(id), amount INTEGER NOT NULL CHECK(amount>=0), recorded_by INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rv_deliveries(id INTEGER PRIMARY KEY, request_id INTEGER UNIQUE NOT NULL REFERENCES rv_requests(id), agent_id INTEGER NOT NULL REFERENCES users(id), assigned_at TEXT NOT NULL, completed_at TEXT);
CREATE TABLE IF NOT EXISTS rv_returns(id INTEGER PRIMARY KEY, request_id INTEGER UNIQUE NOT NULL REFERENCES rv_requests(id), reason TEXT NOT NULL, amount INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL CHECK(status IN('Pending','Settled')), created_at TEXT NOT NULL, settled_at TEXT, settled_by INTEGER REFERENCES users(id));
CREATE TABLE IF NOT EXISTS rv_movements(id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES rv_batches(id), request_id INTEGER REFERENCES rv_requests(id), delta INTEGER NOT NULL, before_qty INTEGER NOT NULL CHECK(before_qty>=0), after_qty INTEGER NOT NULL CHECK(after_qty>=0), reason TEXT NOT NULL, actor INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL, CHECK(after_qty=before_qty+delta));
CREATE TABLE IF NOT EXISTS rv_counts(id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES rv_batches(id), system_qty INTEGER NOT NULL, observed_qty INTEGER NOT NULL CHECK(observed_qty>=0), actor INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rv_conditions(id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES rv_batches(id), outcome TEXT NOT NULL CHECK(outcome IN('Pass','Hold')), note TEXT NOT NULL, actor INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rv_audit(id INTEGER PRIMARY KEY, actor INTEGER NOT NULL REFERENCES users(id), action TEXT NOT NULL, detail TEXT NOT NULL, result TEXT NOT NULL CHECK(result IN('Accepted','Blocked')), elapsed_ms REAL NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rv_tokens(token TEXT PRIMARY KEY, actor INTEGER NOT NULL REFERENCES users(id), action TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rv_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rv_pdca(id INTEGER PRIMARY KEY, stage TEXT NOT NULL CHECK(stage IN('Plan','Do','Check','Act')), note TEXT NOT NULL, actor INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL);
'''
class RuleError(ValueError): pass

def stamp(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def connect(path):
    c=sqlite3.connect(path,timeout=10); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c

def initialize(path):
    c=connect(path)
    try:
        with c: c.executescript(SCHEMA)
    finally: c.close()

def one(c,sql,args=()):
    r=c.execute(sql,args).fetchone()
    if r is None: raise RuleError('Record unavailable')
    return r

def allrows(c,sql,args=()): return c.execute(sql,args).fetchall()
def scalar(c,sql,args=()): return c.execute(sql,args).fetchone()[0]
def role_for(c,uid):
    if not uid: return None
    r=c.execute('''SELECT u.role,u.active,e.account_type,e.status,s.active AS staff_active,r.role AS assigned
        FROM users u LEFT JOIN employee_accounts e ON e.user_id=u.id LEFT JOIN staff_profiles s ON s.id=e.staff_id LEFT JOIN rv_roles r ON r.user_id=u.id WHERE u.id=?''',(uid,)).fetchone()
    if not r or not r['active']: return None
    if r['role']=='admin': return 'admin'
    if r['account_type'] is None: return 'customer'
    if r['status']!='approved' or r['staff_active']!=1: return None
    if r['account_type']=='pharmacist': return 'pharmacist'
    return r['assigned']

def integer(d,key,minimum=1,maximum=1000000):
    try: val=int(d.get(key,''))
    except (ValueError,TypeError): raise RuleError('Invalid '+key)
    if not minimum<=val<=maximum: raise RuleError('Invalid '+key)
    return val

def text(d,key,maxlen=100):
    v=str(d.get(key,'')).strip()
    if not 1<=len(v)<=maxlen: raise RuleError('Enter '+key)
    return v

def code(d,key):
    v=text(d,key,40).upper()
    if not re.fullmatch('[A-Z0-9_-]+',v): raise RuleError('Invalid '+key)
    return v

def flag(d,key): return integer(d,key,0,1)
def state(row,expected):
    if row['status'] not in expected: raise RuleError('Invalid or repeated workflow step')
def active_product(c,pid): return one(c,'SELECT * FROM rv_products WHERE id=? AND active=1',(pid,))
def audit(c,actor,action,detail,result,elapsed): c.execute('INSERT INTO rv_audit(actor,action,detail,result,elapsed_ms,created_at) VALUES(?,?,?,?,?,?)',(actor,action,detail,result,elapsed,stamp()))
def movement(c,bid,delta,reason,actor,rid=None):
    b=one(c,'SELECT quantity FROM rv_batches WHERE id=?',(bid,)); before=b['quantity']; after=before+delta
    if after<0: raise RuleError('Insufficient training stock')
    c.execute('UPDATE rv_batches SET quantity=? WHERE id=?',(after,bid)); c.execute('INSERT INTO rv_movements(batch_id,request_id,delta,before_qty,after_qty,reason,actor,created_at) VALUES(?,?,?,?,?,?,?,?)',(bid,rid,delta,before,after,reason,actor,stamp()))

def execute(c,actor,action,d,token):
    """One atomic command. Failed attempts get a separate audit entry after rollback."""
    start=time.perf_counter()
    try:
        with c:
            c.execute('BEGIN IMMEDIATE')
            role=role_for(c,actor)
            if role not in PERMS.get(action,()): raise RuleError('Permission denied')
            if scalar(c,"SELECT COALESCE((SELECT value FROM rv_settings WHERE key='maintenance'),'0')")=='1' and role!='admin': raise RuleError('Training workspace is in maintenance mode')
            if not re.fullmatch(r'[a-zA-Z0-9_-]{16,100}',str(token)): raise RuleError('Missing transaction token')
            c.execute('INSERT INTO rv_tokens VALUES(?,?,?)',(token,actor,action))
            detail=apply(c,actor,role,action,d)
            audit(c,actor,action,detail,'Accepted',(time.perf_counter()-start)*1000)
        return detail
    except (RuleError,sqlite3.IntegrityError,OverflowError) as e:
        msg=str(e) if isinstance(e,RuleError) else 'Duplicate reference or invalid relationship'
        if c.execute('SELECT 1 FROM users WHERE id=?',(actor,)).fetchone():
            with c: audit(c,actor,action if action in PERMS else 'unknown',msg,'Blocked',(time.perf_counter()-start)*1000)
        raise RuleError(msg) from e

def apply(c,actor,role,a,d):
    if a in ('product_add','product_edit'):
        name=text(d,'name',60)
        if not name.startswith('Training item '): raise RuleError('Use fictional names beginning Training item ')
        vals=(code(d,'code'),name,integer(d,'price',0,100000),integer(d,'reorder',0),flag(d,'verification'),flag(d,'restricted'))
        if a=='product_add':
            i=c.execute('INSERT INTO rv_products(code,name,price,reorder,verification,restricted) VALUES(?,?,?,?,?,?)',vals).lastrowid
        else:
            i=integer(d,'id'); active_product(c,i); c.execute('UPDATE rv_products SET code=?,name=?,price=?,reorder=?,verification=?,restricted=? WHERE id=?',vals+(i,))
        return f'Training product #{i} saved'
    if a=='product_archive':
        i=integer(d,'id'); active_product(c,i)
        if scalar(c,'SELECT COALESCE(SUM(quantity),0) FROM rv_batches WHERE product_id=?',(i,)) or scalar(c,"SELECT COUNT(*) FROM rv_po WHERE product_id=? AND status IN ('Pending','Approved','Acknowledged')",(i,)) or scalar(c,"SELECT COUNT(*) FROM rv_requests WHERE product_id=? AND status NOT IN ('Rejected','Cancelled','Returned','Delivered')",(i,)): raise RuleError('Resolve stock and open records before archive')
        c.execute('UPDATE rv_products SET active=0 WHERE id=?',(i,)); return f'Product #{i} archived; history retained'
    if a in ('supplier_add','supplier_edit'):
        name=text(d,'name',60)
        if not name.startswith('Demo supplier '): raise RuleError('Use fictional names beginning Demo supplier ')
        uid=integer(d,'user_id')
        if role_for(c,uid)!='supplier': raise RuleError('Select an approved supplier account')
        vals=(code(d,'code'),name,uid)
        if a=='supplier_add': i=c.execute('INSERT INTO rv_suppliers(code,name,user_id) VALUES(?,?,?)',vals).lastrowid
        else:
            i=integer(d,'id'); old=one(c,'SELECT * FROM rv_suppliers WHERE id=? AND active=1',(i,))
            if old['user_id']!=uid and scalar(c,'SELECT COUNT(*) FROM rv_po WHERE supplier_id=?',(i,)): raise RuleError('Supplier account cannot be relinked after orders exist')
            c.execute('UPDATE rv_suppliers SET code=?,name=?,user_id=? WHERE id=?',vals+(i,))
        return f'Supplier #{i} saved'
    if a=='supplier_archive':
        i=integer(d,'id'); one(c,'SELECT id FROM rv_suppliers WHERE id=? AND active=1',(i,))
        if scalar(c,"SELECT COUNT(*) FROM rv_po WHERE supplier_id=? AND status IN ('Pending','Approved','Acknowledged')",(i,)): raise RuleError('Resolve open orders first')
        c.execute('UPDATE rv_suppliers SET active=0 WHERE id=?',(i,)); return f'Supplier #{i} archived'
    if a=='po_create':
        sid=integer(d,'supplier_id'); pid=integer(d,'product_id'); p=active_product(c,pid); s=one(c,'SELECT * FROM rv_suppliers WHERE id=? AND active=1',(sid,))
        if p['restricted']: raise RuleError('Restricted training item is disabled')
        if role_for(c,s['user_id'])!='supplier': raise RuleError('Supplier account unavailable')
        i=c.execute("INSERT INTO rv_po(reference,supplier_id,product_id,quantity,status,created_by,created_at) VALUES(?,?,?,?,'Pending',?,?)",(code(d,'reference'),sid,pid,integer(d,'quantity'),actor,stamp())).lastrowid
        return f'PO #{i} created; awaits approval'
    if a in ('po_approve','po_ack','po_cancel','receive'):
        i=integer(d,'id'); p=one(c,'SELECT p.*,s.user_id AS supplier_user FROM rv_po p JOIN rv_suppliers s ON s.id=p.supplier_id WHERE p.id=?',(i,))
        if role=='supplier' and p['supplier_user']!=actor: raise RuleError('Permission denied')
        if a=='po_cancel':
            state(p,('Pending','Approved','Acknowledged')); reason=text(d,'reason',150); c.execute("UPDATE rv_po SET status='Cancelled' WHERE id=?",(i,)); return f'PO #{i} cancelled: {reason}'
        if a=='po_approve':
            state(p,('Pending',)); c.execute("UPDATE rv_po SET status='Approved',approved_by=? WHERE id=?",(actor,i)); return f'PO #{i} approved'
        if a=='po_ack':
            state(p,('Approved',)); c.execute("UPDATE rv_po SET status='Acknowledged' WHERE id=?",(i,)); return f'PO #{i} acknowledged'
        state(p,('Acknowledged',)); product=active_product(c,p['product_id'])
        if product['restricted']: raise RuleError('Restricted training item is disabled')
        if integer(d,'quantity')!=p['quantity']: raise RuleError('Received quantity differs from purchase order')
        try: expiry=date.fromisoformat(text(d,'expiry',10)).isoformat()
        except ValueError: raise RuleError('Invalid expiry date')
        if expiry<=date.today().isoformat(): raise RuleError('Expired training batch blocked')
        outcome=text(d,'condition',4)
        if outcome not in ('Pass','Hold'): raise RuleError('Select condition result')
        gid=c.execute('INSERT INTO rv_grn(po_id,reference,received_by,received_at,condition) VALUES(?,?,?,?,?)',(i,code(d,'reference'),actor,stamp(),outcome)).lastrowid
        bid=c.execute('INSERT INTO rv_batches(grn_id,product_id,code,expiry,quantity,hold) VALUES(?,?,?,?,0,?)',(gid,p['product_id'],code(d,'batch'),expiry,int(outcome=='Hold'))).lastrowid
        movement(c,bid,p['quantity'],f'GRN #{gid} received',actor); c.execute('INSERT INTO rv_conditions(batch_id,outcome,note,actor,created_at) VALUES(?,?,?,?,?)',(bid,outcome,'GRN training condition',actor,stamp())); c.execute("UPDATE rv_po SET status='Received' WHERE id=?",(i,)); return f'GRN #{gid}; batch #{bid}; {outcome}'
    if a in ('adjust','count','condition'):
        bid=integer(d,'id'); b=one(c,'SELECT * FROM rv_batches WHERE id=?',(bid,)); note=text(d,'reason',150)
        if a=='count':
            observed=integer(d,'quantity',0); c.execute('INSERT INTO rv_counts(batch_id,system_qty,observed_qty,actor,created_at) VALUES(?,?,?,?,?)',(bid,b['quantity'],observed,actor,stamp())); return f'Batch #{bid} count recorded: {note}'
        if a=='adjust':
            if role!='admin': raise RuleError('Stock adjustment requires administrator approval')
            qty=integer(d,'quantity',0)
            last=one(c,'SELECT * FROM rv_counts WHERE batch_id=? ORDER BY id DESC LIMIT 1',(bid,))
            if last['observed_qty']!=qty or last['system_qty']!=b['quantity'] or qty==b['quantity']: raise RuleError('Record a new matching count discrepancy before adjustment')
            movement(c,bid,qty-b['quantity'],'Count correction: '+note,actor); return f'Batch #{bid} corrected: {note}'
        outcome=text(d,'condition',4)
        if outcome not in ('Pass','Hold'): raise RuleError('Invalid condition')
        if outcome=='Pass' and b['hold']: raise RuleError('Held batches cannot be released in this training version')
        if outcome=='Hold': c.execute('UPDATE rv_batches SET hold=1 WHERE id=?',(bid,))
        c.execute('INSERT INTO rv_conditions(batch_id,outcome,note,actor,created_at) VALUES(?,?,?,?,?)',(bid,outcome,note,actor,stamp())); return f'Batch #{bid}: condition {outcome}; {note}'
    if a=='request':
        pid=integer(d,'product_id'); p=active_product(c,pid)
        if p['restricted']: raise RuleError('Restricted training item is disabled')
        t=code(d,'training_token')
        if t!='DEMO-VERIFIED' and p['verification']: raise RuleError('Fictional verification token required')
        if t not in ('DEMO-VERIFIED','DEMO-NONE'): raise RuleError('Use a listed simulation token')
        i=c.execute("INSERT INTO rv_requests(reference,customer_id,product_id,quantity,unit_points,token,status,created_at) VALUES(?,?,?,?,?,?,'Pending',?)",(code(d,'reference'),actor,pid,integer(d,'quantity',1,100),p['price'],t,stamp())).lastrowid
        return f'Request #{i} awaits fictional verification'
    if a in ('verify','allocate','cancel_request','bill','pay','assign_delivery','deliver','return_request','settle_return'):
        i=integer(d,'id'); r=one(c,'SELECT * FROM rv_requests WHERE id=?',(i,)); p=one(c,'SELECT * FROM rv_products WHERE id=?',(r['product_id'],))
        if role=='customer' and r['customer_id']!=actor: raise RuleError('Permission denied')
        if a=='verify':
            state(r,('Pending',)); decision=text(d,'decision',10)
            if decision not in ('Verified','Rejected'): raise RuleError('Invalid decision')
            note=text(d,'reason',150)
            if decision=='Verified' and (p['restricted'] or not p['active'] or (p['verification'] and r['token']!='DEMO-VERIFIED')): raise RuleError('Training verification blocked')
            c.execute('UPDATE rv_requests SET status=?,verified_by=?,verified_at=?,note=? WHERE id=?',(decision,actor,stamp(),note,i)); return f'Request #{i}: {decision}; {note}'
        if a=='cancel_request':
            state(r,('Pending','Verified','Allocated','Billed','Paid') if role=='admin' else ('Pending','Verified')); note=text(d,'reason',150)
            if r['status'] in ('Allocated','Billed','Paid'):
                for al in allrows(c,'SELECT * FROM rv_allocations WHERE request_id=?',(i,)):
                    movement(c,al['batch_id'],al['quantity'],'Cancelled virtual allocation: '+note,actor,i)
                if r['status']=='Paid':
                    amount=one(c,'SELECT p.amount FROM rv_payments p JOIN rv_bills b ON b.id=p.bill_id WHERE b.request_id=?',(i,))['amount']
                    c.execute("INSERT INTO rv_returns(request_id,reason,amount,status,created_at,settled_at,settled_by) VALUES(?,?,?,'Settled',?,?,?)",(i,note,amount,stamp(),stamp(),actor))
            c.execute("UPDATE rv_requests SET status='Cancelled',note=? WHERE id=?",(note,i)); return f'Request #{i} cancelled: {note}'
        if a=='allocate':
            state(r,('Verified',))
            if p['restricted'] or not p['active']: raise RuleError('Training product unavailable')
            batches=allrows(c,'SELECT * FROM rv_batches WHERE product_id=? AND expiry>? AND hold=0 AND quantity>0 ORDER BY expiry,id',(r['product_id'],date.today().isoformat()))
            if sum(b['quantity'] for b in batches)<r['quantity']: raise RuleError('Insufficient eligible training stock')
            left=r['quantity']
            for b in batches:
                take=min(left,b['quantity']); movement(c,b['id'],-take,'FEFO training allocation',actor,i); c.execute('INSERT INTO rv_allocations(request_id,batch_id,quantity) VALUES(?,?,?)',(i,b['id'],take)); left-=take
                if not left: break
            c.execute("UPDATE rv_requests SET status='Allocated',allocated_by=?,allocated_at=? WHERE id=?",(actor,stamp(),i)); return f'Request #{i}: fictional stock allocated'
        if a in ('bill','pay','assign_delivery','deliver'):
            if p['restricted'] or not p['active'] or scalar(c,'SELECT COUNT(*) FROM rv_allocations a JOIN rv_batches b ON b.id=a.batch_id WHERE a.request_id=? AND (b.hold=1 OR b.expiry<=?)',(i,date.today().isoformat())):
                raise RuleError('Allocation is no longer eligible; administrator must cancel and review')
        if a=='bill':
            state(r,('Allocated',)); total=r['quantity']*r['unit_points']; bid=c.execute('INSERT INTO rv_bills(request_id,total,cashier_id,created_at) VALUES(?,?,?,?)',(i,total,actor,stamp())).lastrowid; c.execute("UPDATE rv_requests SET status='Billed' WHERE id=?",(i,)); return f'Demo bill #{bid}: {total} points'
        if a=='pay':
            state(r,('Billed',)); b=one(c,'SELECT * FROM rv_bills WHERE request_id=?',(i,)); amount=integer(d,'amount',0,10000000)
            if amount!=b['total']: raise RuleError('Demo payment must match bill')
            c.execute('INSERT INTO rv_payments(bill_id,amount,recorded_by,created_at) VALUES(?,?,?,?)',(b['id'],amount,actor,stamp())); c.execute("UPDATE rv_requests SET status='Paid' WHERE id=?",(i,)); return f'Bill #{b["id"]}: simulated payment recorded'
        if a=='assign_delivery':
            state(r,('Paid',)); agent=integer(d,'agent_id')
            if role_for(c,agent)!='delivery': raise RuleError('Select approved delivery role')
            c.execute('INSERT INTO rv_deliveries(request_id,agent_id,assigned_at) VALUES(?,?,?)',(i,agent,stamp())); return f'Request #{i}: fictional delivery assigned'
        if a=='deliver':
            state(r,('Paid',)); dl=one(c,'SELECT * FROM rv_deliveries WHERE request_id=?',(i,))
            if role=='delivery' and dl['agent_id']!=actor: raise RuleError('Permission denied')
            c.execute('UPDATE rv_deliveries SET completed_at=? WHERE request_id=?',(stamp(),i)); c.execute("UPDATE rv_requests SET status='Delivered' WHERE id=?",(i,)); return f'Request #{i}: simulated completion'
        if a=='return_request':
            state(r,('Delivered',)); reason=text(d,'reason',150); c.execute("INSERT INTO rv_returns(request_id,reason,status,created_at) VALUES(?,?,'Pending',?)",(i,reason,stamp())); c.execute("UPDATE rv_requests SET status='Return pending' WHERE id=?",(i,)); return f'Request #{i}: return requested'
        state(r,('Return pending',)); b=one(c,'SELECT b.*,p.amount FROM rv_bills b JOIN rv_payments p ON p.bill_id=b.id WHERE b.request_id=?',(i,)); c.execute("UPDATE rv_returns SET status='Settled',amount=?,settled_at=?,settled_by=? WHERE request_id=? AND status='Pending'",(b['amount'],stamp(),actor,i)); c.execute("UPDATE rv_requests SET status='Returned' WHERE id=?",(i,)); return f'Request #{i}: demo refund {b["amount"]} points; no stock returned to usable inventory'
    if a=='assign_role':
        uid=integer(d,'user_id'); r=text(d,'role',20)
        e=one(c,"SELECT e.account_type FROM employee_accounts e JOIN users u ON u.id=e.user_id JOIN staff_profiles s ON s.id=e.staff_id WHERE e.user_id=? AND e.status='approved' AND u.active=1 AND s.active=1",(uid,))
        if e['account_type']!='staff' or r not in (*ASSIGNABLE,'none'): raise RuleError('Select approved staff and an allowed role')
        if r=='none': c.execute('DELETE FROM rv_roles WHERE user_id=?',(uid,))
        else: c.execute('INSERT INTO rv_roles VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET role=excluded.role',(uid,r))
        return f'Access for employee #{uid}: {r}'
    if a=='maintenance':
        v=flag(d,'enabled'); c.execute("INSERT INTO rv_settings VALUES('maintenance',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(str(v),)); return f'Training maintenance: {v}'
    if a=='pdca_note':
        stage=text(d,'stage',5)
        if stage not in ('Plan','Do','Check','Act'): raise RuleError('Invalid PDCA stage')
        c.execute('INSERT INTO rv_pdca(stage,note,actor,created_at) VALUES(?,?,?,?)',(stage,text(d,'note',500),actor,stamp())); return 'PDCA evidence note recorded'
    raise RuleError('Unknown action')

def metrics(c):
    result={}
    for k,q in {'products':'SELECT COUNT(*) FROM rv_products WHERE active=1','eligible_units':"SELECT COALESCE(SUM(b.quantity),0) FROM rv_batches b JOIN rv_products p ON p.id=b.product_id WHERE b.hold=0 AND b.expiry>date('now') AND p.active=1 AND p.restricted=0",'held_units':"SELECT COALESCE(SUM(quantity),0) FROM rv_batches WHERE hold=1 OR expiry<=date('now')",'expired_stock_units':"SELECT COALESCE(SUM(quantity),0) FROM rv_batches WHERE expiry<=date('now')",'pending_po':"SELECT COUNT(*) FROM rv_po WHERE status IN('Pending','Approved','Acknowledged')",'pending_requests':"SELECT COUNT(*) FROM rv_requests WHERE status IN('Pending','Verified','Allocated','Billed','Paid','Return pending')",'blocked':'SELECT COUNT(*) FROM rv_audit WHERE result=\'Blocked\'','actions':'SELECT COUNT(*) FROM rv_audit','counts':'SELECT COUNT(*) FROM rv_counts','accurate_counts':'SELECT COUNT(*) FROM rv_counts WHERE system_qty=observed_qty','condition_checks':'SELECT COUNT(*) FROM rv_conditions','condition_holds':"SELECT COUNT(*) FROM rv_conditions WHERE outcome='Hold'",'payments':'SELECT COUNT(*) FROM rv_payments','billing_discrepancies':'SELECT COUNT(*) FROM rv_payments p JOIN rv_bills b ON b.id=p.bill_id WHERE p.amount!=b.total','verified':'SELECT COUNT(*) FROM rv_requests WHERE verified_at IS NOT NULL','allocated':'SELECT COUNT(*) FROM rv_allocations','returned':"SELECT COUNT(*) FROM rv_returns WHERE status='Settled'",'requests':'SELECT COUNT(*) FROM rv_requests','delivered':'SELECT COUNT(*) FROM rv_deliveries WHERE completed_at IS NOT NULL'}.items(): result[k]=scalar(c,q)
    result['verification_seconds']=scalar(c,"SELECT AVG((julianday(verified_at)-julianday(created_at))*86400) FROM rv_requests WHERE verified_at IS NOT NULL")
    result['avg_action_ms']=scalar(c,'SELECT AVG(elapsed_ms) FROM rv_audit')
    return result

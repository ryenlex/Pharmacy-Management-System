"""Pharmacy Handler academic simulation. Desktop code is retained separately."""
import os, sqlite3, secrets, math, re, io
from datetime import date, datetime, timedelta
from pathlib import Path
from functools import wraps
from decimal import Decimal, InvalidOperation
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, g, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from database import db as legacy

ROOT = Path(__file__).resolve().parent

def create_app(config=None):
    app = Flask(__name__)
    app.config.update(SECRET_KEY=os.getenv('SECRET_KEY') or secrets.token_hex(32), DATABASE=os.getenv('PHARMACY_DB', str(ROOT/'database/pharmacy.db')), SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=os.getenv('HTTPS_ONLY')=='1', MAX_CONTENT_LENGTH=128*1024)
    if config: app.config.update(config)
    path=Path(app.config['DATABASE']); path.parent.mkdir(parents=True,exist_ok=True)
    legacy.DB_PATH=path
    legacy.initialize_database()
    with sqlite3.connect(path) as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, full_name TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','member')));
        CREATE TABLE IF NOT EXISTS visits(id TEXT NOT NULL, day TEXT NOT NULL, PRIMARY KEY(id,day));
        CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, item_name TEXT NOT NULL, medicine_id INTEGER, quantity INTEGER NOT NULL, total_cents INTEGER NOT NULL, created_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Simulated');
        CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,category TEXT NOT NULL,rating INTEGER NOT NULL,comment TEXT NOT NULL,created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS improvements(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL,baseline TEXT NOT NULL,target TEXT NOT NULL,owner TEXT NOT NULL,stage TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS risks(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL,severity INTEGER NOT NULL,occurrence INTEGER NOT NULL,detection INTEGER NOT NULL,action TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS preferences(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT,actor TEXT NOT NULL,action TEXT NOT NULL,created_at TEXT NOT NULL);
        ''')
        if 'active' not in [r[1] for r in c.execute('PRAGMA table_info(users)')]: c.execute('ALTER TABLE users ADD COLUMN active INTEGER NOT NULL DEFAULT 1')
        # Additive migration: existing inventory, users, orders and TQM records are retained.
        c.executescript('''
        CREATE TABLE IF NOT EXISTS staff_profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            staff_code TEXT NOT NULL UNIQUE COLLATE NOCASE,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL,
            branch TEXT NOT NULL,
            responsibility TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS staff_order_assignments (
            order_id INTEGER PRIMARY KEY REFERENCES orders(id),
            staff_id INTEGER NOT NULL REFERENCES staff_profiles(id),
            branch TEXT NOT NULL,
            assigned_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS staff_activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            staff_id INTEGER NOT NULL REFERENCES staff_profiles(id),
            actor TEXT NOT NULL, action TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS employee_accounts (
            user_id INTEGER PRIMARY KEY REFERENCES users(id),
            account_type TEXT NOT NULL CHECK(account_type IN ('staff','pharmacist')),
            staff_code TEXT NOT NULL COLLATE NOCASE,
            branch TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
            staff_id INTEGER UNIQUE REFERENCES staff_profiles(id),
            requested_at TEXT NOT NULL,
            reviewed_at TEXT,
            reviewed_by TEXT
        );
        CREATE TABLE IF NOT EXISTS calendar_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            event_date TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '',
            event_type TEXT NOT NULL DEFAULT 'Task',
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS employee_status_idx ON employee_accounts(status);
        CREATE INDEX IF NOT EXISTS staff_assignments_staff_idx ON staff_order_assignments(staff_id);
        CREATE INDEX IF NOT EXISTS staff_activity_staff_idx ON staff_activity(staff_id,id);
        CREATE INDEX IF NOT EXISTS calendar_event_date_idx ON calendar_events(event_date);
        ''')
        # Never seed known admin credentials. Setup through command line only.
    def conn():
        if 'db' not in g:
            g.db=sqlite3.connect(app.config['DATABASE'],timeout=10); g.db.row_factory=sqlite3.Row; g.db.execute('PRAGMA foreign_keys=ON')
        return g.db
    @app.teardown_appcontext
    def close(exc):
        if 'db' in g: g.db.close()
    def rows(sql,args=()): return conn().execute(sql,args).fetchall()
    def scalar(sql,args=()): return conn().execute(sql,args).fetchone()[0]
    def now(): return datetime.now().isoformat(timespec='seconds')
    def setting(key,default):
        r=rows('SELECT value FROM preferences WHERE key=?',(key,)); return r[0][0] if r else default
    def threshold(): return int(setting('threshold','10'))
    def log(action): conn().execute('INSERT INTO audit(actor,action,created_at) VALUES(?,?,?)',(g.user['username'] if g.user else 'system',action,now()))
    def csrf():
        if '_csrf' not in session: session['_csrf']=secrets.token_urlsafe(32)
        return session['_csrf']
    @app.before_request
    def before():
        if request.endpoint=='static': return
        g.user=None
        if session.get('user_id'):
            r=rows("""SELECT u.id,u.username,u.full_name,u.active,
                CASE WHEN e.user_id IS NOT NULL THEN e.account_type ELSE u.role END AS role,
                e.staff_id FROM users u LEFT JOIN employee_accounts e ON e.user_id=u.id
                LEFT JOIN staff_profiles s ON s.id=e.staff_id
                WHERE u.id=? AND u.active=1 AND (e.user_id IS NULL OR (e.status='approved' AND s.active=1))""",(session['user_id'],))
            if r: g.user=r[0]
            else: session.clear()
        if request.method=='POST' and not secrets.compare_digest(session.get('_csrf','missing'),request.form.get('_csrf','')): abort(400,'Invalid or missing form token. Reload the page.')
        if request.method=='GET' and request.endpoint and not (g.user and g.user['role']=='admin'):
            if 'visitor' not in session: session['visitor']=secrets.token_hex(16)
            with conn(): conn().execute('INSERT OR IGNORE INTO visits VALUES(?,?)',(session['visitor'],date.today().isoformat()))
    @app.context_processor
    def context(): return dict(csrf=csrf, today=date.today().isoformat(), soon=(date.today()+timedelta(days=30)).isoformat(), threshold=threshold(), user=getattr(g,'user',None))
    @app.after_request
    def headers(response):
        response.headers['X-Content-Type-Options']='nosniff'; response.headers['X-Frame-Options']='DENY'; response.headers['Referrer-Policy']='same-origin'
        if request.endpoint!='static': response.headers['Cache-Control']='no-store'
        return response
    def protected(role=None):
        def decorator(fn):
            @wraps(fn)
            def inner(*a,**kw):
                if not g.user: return redirect(url_for('login'))
                if role and g.user['role']!=role: abort(403)
                return fn(*a,**kw)
            return inner
        return decorator
    admin=protected('admin'); member=protected('member')
    def go(endpoint,msg): flash(msg); return redirect(url_for(endpoint))
    @app.route('/login',methods=['GET','POST'])
    def login():
        if g.user and request.method=='POST': return redirect(url_for('home'))
        if request.method=='POST':
            username=request.form.get('username','').strip(); pw=request.form.get('password','')
            r=rows("""SELECT u.*,e.status AS approval_status,s.active AS profile_active
                FROM users u LEFT JOIN employee_accounts e ON e.user_id=u.id
                LEFT JOIN staff_profiles s ON s.id=e.staff_id WHERE u.username=?""",(username,))
            if r and len(pw)<=128 and check_password_hash(r[0]['password_hash'],pw):
                account=r[0]
                if account['approval_status']=='pending': flash('Your employee registration is awaiting administrator approval.')
                elif account['approval_status']=='rejected': flash('Your employee registration was declined. Contact the administrator.')
                elif not account['active'] or (account['approval_status'] is not None and (account['approval_status']!='approved' or account['profile_active']!=1)): flash('This account is inactive. Contact the administrator.')
                else:
                    visitor=session.get('visitor',secrets.token_hex(16)); session.clear(); session.update(user_id=account['id'],visitor=visitor); return redirect(url_for('home'))
            else: flash('Invalid credentials or inactive account.')
        return render_template('auth.html',register=False,form={})
    @app.route('/register',methods=['GET','POST'])
    def register():
        if g.user: return redirect(url_for('home'))
        form={'account_type':'customer','full_name':'','username':'','staff_code':'','branch':''}
        if request.method=='POST':
            form={k:request.form.get(k,'customer' if k=='account_type' else '').strip() for k in form}
            name,username,kind=form['full_name'],form['username'],form['account_type']; pw=request.form.get('password','')
            form['staff_code']=form['staff_code'].upper()
            employee=kind in ('staff','pharmacist')
            if kind not in ('customer','staff','pharmacist'): flash('Select a valid account type.')
            elif not 1<=len(name)<=80 or not re.fullmatch(r'[A-Za-z0-9_.-]{3,32}',username) or not (12 if employee else 10)<=len(pw)<=128 or pw!=request.form.get('confirm'): flash('Use a fictional display name, 3–32 valid username characters and matching passwords (customer: at least 10 characters; employee: at least 12).')
            elif employee and not (re.fullmatch(r'[A-Z0-9_-]{2,24}',form['staff_code']) and 1<=len(form['branch'])<=80): flash('Enter a valid fictional employee ID (2–24 letters, digits, hyphens or underscores) and branch.')
            else:
                try:
                    with conn():
                        cur=conn().execute("INSERT INTO users(username,password_hash,full_name,role,active) VALUES(?,?,?,'member',?)",(username,generate_password_hash(pw),name,0 if employee else 1))
                        if employee:
                            conn().execute('INSERT INTO employee_accounts(user_id,account_type,staff_code,branch,requested_at) VALUES(?,?,?,?,?)',(cur.lastrowid,kind,form['staff_code'],form['branch'],now()))
                    return go('login','Registration submitted. Wait for administrator approval before signing in.' if employee else 'Demo customer account created. Sign in.')
                except sqlite3.IntegrityError: flash('Username already exists.')
        return render_template('auth.html',register=True,form=form)
    @app.post('/logout')
    def logout(): session.clear(); return redirect(url_for('login'))
    @app.route('/')
    def home():
        if not g.user or g.user['role']=='member': return redirect(url_for('catalogue'))
        if g.user['role'] in ('staff','pharmacist'): return redirect(url_for('employee_dashboard'))
        stats=[('Inventory records',scalar('SELECT COUNT(*) FROM medicines')),('Units in stock',scalar('SELECT COALESCE(SUM(quantity),0) FROM medicines')),('Low stock',scalar('SELECT COUNT(*) FROM medicines WHERE quantity<=?',(threshold(),))),('Expired',scalar('SELECT COUNT(*) FROM medicines WHERE expiry_date<?',(date.today().isoformat(),))),('Demo members',scalar("SELECT COUNT(*) FROM users WHERE role='member' AND NOT EXISTS (SELECT 1 FROM employee_accounts e WHERE e.user_id=users.id)")),('Simulated orders',scalar('SELECT COUNT(*) FROM orders')),('Active staff',scalar('SELECT COUNT(*) FROM staff_profiles WHERE active=1'))]
        return render_template('dashboard.html',stats=stats,activity=rows('SELECT * FROM audit ORDER BY id DESC LIMIT 8'),low=rows('SELECT * FROM medicines WHERE quantity<=? ORDER BY quantity LIMIT 8',(threshold(),)))
    @app.route('/medicines')
    @admin
    def medicines():
        q=request.args.get('q','').strip(); cat=request.args.get('category',''); status=request.args.get('status',''); sql='SELECT * FROM medicines WHERE (name LIKE ? OR category LIKE ?)'; args=['%'+q+'%']*2
        if cat: sql+=' AND category=?';args.append(cat)
        if status=='low': sql+=' AND quantity<=?';args.append(threshold())
        if status=='expired': sql+=' AND expiry_date<?';args.append(date.today().isoformat())
        if status=='soon': sql+=' AND expiry_date BETWEEN ? AND ?';args.extend([date.today().isoformat(),(date.today()+timedelta(days=30)).isoformat()])
        return render_template('medicines.html',medicines=rows(sql+' ORDER BY name COLLATE NOCASE',args),categories=rows('SELECT name FROM categories ORDER BY name'),q=q,cat=cat,status=status)
    def history(mid,old,new,action): conn().execute('INSERT INTO stock_history(medicine_id,old_quantity,new_quantity,change_amount,action,changed_at) VALUES(?,?,?,?,?,?)',(mid,old,new,new-old,action,now()))
    @app.route('/medicines/add',methods=['GET','POST'])
    @app.route('/medicines/<int:mid>/edit',methods=['GET','POST'])
    @admin
    def medicine_form(mid=None):
        r=rows('SELECT * FROM medicines WHERE id=?',(mid,)) if mid else []; old=r[0] if r else None
        if mid and old is None: abort(404)
        form=dict(old) if old else dict(name='',category='Other',quantity=0,price='0.00',expiry_date='')
        if request.method=='POST':
            form={k:request.form.get(k,'').strip() for k in ('name','category','quantity','price','expiry_date')}
            try:
                name,cat=form['name'],form['category']; qty=int(form['quantity']); price=Decimal(form['price']); expiry=date.fromisoformat(form['expiry_date']).isoformat()
                if not 1<=len(name)<=100 or not 1<=len(cat)<=60 or not 0<=qty<=1000000 or not price.is_finite() or not 0<=price<=1000000 or price!=price.quantize(Decimal('0.01')): raise ValueError
                with conn():
                    conn().execute('BEGIN IMMEDIATE')
                    duplicate=rows('SELECT id FROM medicines WHERE lower(trim(name))=lower(?) AND category=? AND expiry_date=? AND id!=?',(name,cat,expiry,mid or -1))
                    if duplicate: raise ValueError('Duplicate name, category and expiry combination.')
                    conn().execute('INSERT OR IGNORE INTO categories(name) VALUES(?)',(cat,))
                    if mid:
                        current=rows('SELECT quantity FROM medicines WHERE id=?',(mid,))
                        if not current: abort(404)
                        conn().execute('UPDATE medicines SET name=?,category=?,quantity=?,price=?,expiry_date=?,last_updated=? WHERE id=?',(name,cat,qty,float(price),expiry,now(),mid)); history(mid,current[0][0],qty,'Edit'); log('Updated inventory #'+str(mid))
                    else:
                        cur=conn().execute('INSERT INTO medicines(name,category,quantity,price,expiry_date,last_updated) VALUES(?,?,?,?,?,?)',(name,cat,qty,float(price),expiry,now())); history(cur.lastrowid,0,qty,'Add');log('Added inventory #'+str(cur.lastrowid))
                return go('medicines','Inventory record saved.')
            except (ValueError,InvalidOperation,OverflowError) as exc: flash(str(exc) if str(exc).startswith('Duplicate') else 'Check name, category, whole nonnegative quantity, price (2 decimals) and expiry date.')
        return render_template('medicine_form.html',form=form,mid=mid,categories=rows('SELECT name FROM categories ORDER BY name'))
    @app.post('/medicines/<int:mid>/delete')
    @admin
    def delete_medicine(mid):
        with conn():
            conn().execute('BEGIN IMMEDIATE'); r=rows('SELECT quantity FROM medicines WHERE id=?',(mid,))
            if not r: abort(404)
            history(mid,r[0][0],0,'Delete');conn().execute('DELETE FROM medicines WHERE id=?',(mid,));log('Deleted inventory #'+str(mid))
        return go('medicines','Record deleted; history retained.')
    @app.route('/categories',methods=['GET','POST'])
    @admin
    def categories():
        if request.method=='POST':
            name=request.form.get('name','').strip()
            if 1<=len(name)<=60:
                with conn(): conn().execute('INSERT OR IGNORE INTO categories(name) VALUES(?)',(name,));log('Added category')
                return go('categories','Category saved.')
            flash('Enter a category name.')
        return render_template('categories.html',items=rows('SELECT c.name,COUNT(m.id) AS count FROM categories c LEFT JOIN medicines m ON c.name=m.category GROUP BY c.id ORDER BY c.name'))
    @app.route('/calendar',methods=['GET','POST'])
    @admin
    def calendar():
        if request.method=='POST':
            title=request.form.get('title','').strip()
            event_date=request.form.get('event_date','').strip()
            details=request.form.get('details','').strip()
            event_type=request.form.get('event_type','Task').strip()
            if not (1<=len(title)<=80):
                return go('calendar','Enter an event title up to 80 characters.')
            try:
                event_date=date.fromisoformat(event_date).isoformat()
            except ValueError:
                return go('calendar','Choose a valid event date.')
            if len(details)>240:
                return go('calendar','Keep details within 240 characters.')
            if event_type not in ('Task','Meeting','Delivery','Expiry','Reminder'):
                event_type='Task'
            with conn():
                conn().execute('INSERT INTO calendar_events(title,event_date,details,event_type,created_by,created_at) VALUES(?,?,?,?,?,?)',(title,event_date,details,event_type,g.user['username'],now()))
                log(f'Added calendar event: {title} on {event_date}')
            return go('calendar','Calendar event added.')
        expiry_rows=rows('SELECT id,name,category,expiry_date,quantity FROM medicines ORDER BY expiry_date')
        event_rows=rows('SELECT * FROM calendar_events ORDER BY event_date,id DESC')
        return render_template('calendar.html',
            items=expiry_rows,
            events=event_rows,
            expiry_json=[dict(r) for r in expiry_rows],
            events_json=[dict(r) for r in event_rows])

    @app.post('/calendar/events/<int:eid>/delete')
    @admin
    def calendar_event_delete(eid):
        with conn():
            conn().execute('DELETE FROM calendar_events WHERE id=?',(eid,))
            log(f'Deleted calendar event #{eid}')
        return go('calendar','Calendar event removed.')
    @app.route('/history')
    @admin
    def stock_history(): return render_template('records.html',heading='Stock history',headers=['Medicine ID','Old','New','Change','Action','Time'],items=rows('SELECT medicine_id,old_quantity,new_quantity,change_amount,action,changed_at FROM stock_history ORDER BY id DESC LIMIT 500'))
    @app.route('/catalogue')
    def catalogue():
        q=request.args.get('q','').strip()
        # The demo catalogue only exposes explicitly fictional items, never imported inventory.
        return render_template('catalogue.html',items=rows("SELECT * FROM medicines WHERE name LIKE 'Demo item %' AND quantity>0 AND expiry_date>=? AND name LIKE ? ORDER BY name",(date.today().isoformat(),'%'+q+'%')),q=q)
    @app.post('/simulate/<int:mid>')
    @member
    def simulate(mid):
        try:
            qty=int(request.form.get('quantity','1'))
            if not 1<=qty<=10: raise ValueError
        except (ValueError,AssertionError): return go('catalogue','Choose 1–10 demo units.')
        with conn():
            conn().execute('BEGIN IMMEDIATE'); r=rows("SELECT * FROM medicines WHERE id=? AND name LIKE 'Demo item %' AND quantity>=? AND expiry_date>=?",(mid,qty,date.today().isoformat()))
            if not r: return go('catalogue','Demo item unavailable.')
            item=r[0]; cents=int(round(item['price']*100))*qty
            conn().execute('INSERT INTO orders(user_id,item_name,medicine_id,quantity,total_cents,created_at) VALUES(?,?,?,?,?,?)',(g.user['id'],item['name'],mid,qty,cents,now()));conn().execute('UPDATE medicines SET quantity=quantity-?,last_updated=? WHERE id=?',(qty,now(),mid));history(mid,item['quantity'],item['quantity']-qty,'Simulation');log('Simulated order')
        return go('orders','Simulation saved. No payment, delivery or real medicine sale.')
    @app.route('/orders')
    @protected()
    def orders():
        if g.user['role'] not in ('admin','member'): abort(403)
        sql='SELECT o.id,u.username,o.item_name,o.quantity,o.total_cents/100.0,o.status,o.created_at FROM orders o JOIN users u ON u.id=o.user_id'; args=()
        if g.user['role']!='admin': sql+=' WHERE o.user_id=?';args=(g.user['id'],)
        return render_template('records.html',heading='Simulated orders',headers=['ID','Demo username','Item','Units','Demo total (INR)','Status','Date'],items=rows(sql+' ORDER BY o.id DESC',args))
    @app.route('/customers')
    @admin
    def customers(): return render_template('customers.html',items=rows("SELECT u.id,u.username,u.full_name,u.active,COUNT(o.id) AS orders FROM users u LEFT JOIN orders o ON o.user_id=u.id WHERE u.role='member' AND NOT EXISTS (SELECT 1 FROM employee_accounts e WHERE e.user_id=u.id) GROUP BY u.id ORDER BY u.id DESC"))
    @app.post('/customers/<int:uid>/toggle')
    @admin
    def toggle(uid):
        with conn():
            cur=conn().execute("UPDATE users SET active=1-active WHERE id=? AND role='member' AND NOT EXISTS (SELECT 1 FROM employee_accounts e WHERE e.user_id=users.id)",(uid,));
            if not cur.rowcount: abort(404)
            log('Changed demo account status #'+str(uid))
        return go('customers','Account status updated.')
    STAFF_ROLES = ('Pharmacist','Pharmacy technician','Inventory specialist','Sales associate','Pharma representative','Branch manager')
    def staff_log(staff_id, action):
        conn().execute('INSERT INTO staff_activity(staff_id,actor,action,created_at) VALUES(?,?,?,?)', (staff_id,g.user['username'],action,now()))
        log('Staff #'+str(staff_id)+': '+action)
    @app.get('/staff/registrations')
    @admin
    def staff_registrations():
        items=rows("""SELECT e.*,u.username,u.full_name,u.active AS account_active,
            s.id AS matching_id,s.full_name AS matching_name,s.role AS matching_role,s.branch AS matching_branch,s.active AS matching_active,
            (SELECT user_id FROM employee_accounts WHERE staff_id=s.id) AS linked_user
            FROM employee_accounts e JOIN users u ON u.id=e.user_id
            LEFT JOIN staff_profiles s ON s.staff_code=e.staff_code
            ORDER BY CASE e.status WHEN 'pending' THEN 0 ELSE 1 END,e.requested_at DESC""")
        return render_template('staff_registrations.html',items=items)
    @app.post('/staff/registrations/<int:uid>/review')
    @admin
    def staff_review(uid):
        decision=request.form.get('decision','')
        if decision not in ('approve','reject'): abort(400)
        try:
            with conn():
                conn().execute('BEGIN IMMEDIATE')
                found=rows("SELECT e.*,u.full_name FROM employee_accounts e JOIN users u ON u.id=e.user_id WHERE e.user_id=? AND e.status='pending'",(uid,))
                if not found: return go('staff_registrations','This request has already been reviewed or does not exist.')
                a=found[0]; sid=None
                if decision=='approve':
                    existing=rows('SELECT * FROM staff_profiles WHERE staff_code=?',(a['staff_code'],))
                    if existing:
                        p=existing[0]
                        if request.form.get('link_existing')!='yes' or not p['active'] or rows('SELECT user_id FROM employee_accounts WHERE staff_id=?',(p['id'],)) or (p['role']=='Pharmacist')!=(a['account_type']=='pharmacist') or p['full_name'].casefold()!=a['full_name'].casefold() or p['branch'].casefold()!=a['branch'].casefold():
                            return go('staff_registrations','Existing profile must be active, unlinked and match the requested name, branch and account type. Confirm the link or decline the request.')
                        sid=p['id']
                    else:
                        if request.form.get('link_existing')=='yes': return go('staff_registrations','Profile no longer matches. Reload and review again.')
                        role='Pharmacist' if a['account_type']=='pharmacist' else 'Pharmacy technician'
                        sid=conn().execute('INSERT INTO staff_profiles(staff_code,full_name,role,branch,responsibility,created_at) VALUES(?,?,?,?,?,?)',(a['staff_code'],a['full_name'],role,a['branch'],'',now())).lastrowid
                    conn().execute('UPDATE users SET active=1 WHERE id=?',(uid,))
                    staff_log(sid,'Approved employee login #'+str(uid))
                else:
                    conn().execute('UPDATE users SET active=0 WHERE id=?',(uid,))
                    log('Declined employee registration #'+str(uid))
                conn().execute('UPDATE employee_accounts SET status=?,staff_id=?,reviewed_at=?,reviewed_by=? WHERE user_id=?',('approved' if decision=='approve' else 'rejected',sid,now(),g.user['username'],uid))
            return go('staff_registrations','Registration approved.' if decision=='approve' else 'Registration declined.')
        except sqlite3.IntegrityError: return go('staff_registrations','Registration could not be linked. Check the staff ID and try again.')
    @app.get('/employee')
    @protected()
    def employee_dashboard():
        if g.user['role'] not in ('staff','pharmacist'): abort(403)
        sid=g.user['staff_id']
        profile=rows('SELECT * FROM staff_profiles WHERE id=? AND active=1',(sid,))
        if not profile: abort(403)
        assignments=rows("""SELECT o.id,o.item_name,o.quantity,o.total_cents,a.branch,a.assigned_at
            FROM staff_order_assignments a JOIN orders o ON o.id=a.order_id WHERE a.staff_id=? AND o.status='Simulated' ORDER BY a.assigned_at DESC""",(sid,))
        return render_template('employee_dashboard.html',profile=profile[0],assignments=assignments,
            units=sum(r['quantity'] for r in assignments),value=sum(r['total_cents'] for r in assignments)/100,
            activity=rows('SELECT action,created_at FROM staff_activity WHERE staff_id=? ORDER BY id DESC LIMIT 50',(sid,)))
    @app.get('/about')
    def about():
        return render_template('about.html')
    @app.get('/staff')
    @admin
    def staff():
        q=request.args.get('q','').strip()[:100]; branch=request.args.get('branch',''); role=request.args.get('role',''); status=request.args.get('status','')
        sql='''SELECT s.*, COUNT(o.id) AS sales_count, COALESCE(SUM(o.quantity),0) AS units,
               COALESCE(SUM(o.total_cents),0) AS sales_cents
               FROM staff_profiles s LEFT JOIN staff_order_assignments a ON a.staff_id=s.id
               LEFT JOIN orders o ON o.id=a.order_id AND o.status='Simulated' WHERE 1=1'''
        args=[]
        if q:
            sql+=' AND (s.full_name LIKE ? OR s.staff_code LIKE ?)'; args.extend(['%'+q+'%']*2)
        if branch: sql+=' AND s.branch=?'; args.append(branch)
        if role in STAFF_ROLES: sql+=' AND s.role=?'; args.append(role)
        if status in ('active','inactive'): sql+=' AND s.active=?'; args.append(int(status=='active'))
        items=rows(sql+' GROUP BY s.id ORDER BY s.full_name COLLATE NOCASE,s.id',args)
        branches=rows('SELECT DISTINCT branch FROM staff_profiles ORDER BY branch COLLATE NOCASE')
        branch_results=rows('''SELECT a.branch,COUNT(o.id) AS sales_count,SUM(o.quantity) AS units,SUM(o.total_cents) AS sales_cents
            FROM staff_order_assignments a JOIN orders o ON o.id=a.order_id WHERE o.status='Simulated'
            GROUP BY a.branch ORDER BY sales_cents DESC,a.branch''')
        metrics=[('Staff profiles',scalar('SELECT COUNT(*) FROM staff_profiles')),('Active staff',scalar('SELECT COUNT(*) FROM staff_profiles WHERE active=1')),('Current branches',len(branches)),('Attributed simulations',scalar("SELECT COUNT(*) FROM staff_order_assignments a JOIN orders o ON o.id=a.order_id WHERE o.status='Simulated'"))]
        return render_template('staff.html',items=items,branches=branches,roles=STAFF_ROLES,q=q,branch=branch,role=role,status=status,metrics=metrics,branch_results=branch_results,max_sales=max([1]+[i['sales_count'] for i in items]),unassigned=scalar("SELECT COUNT(*) FROM orders o WHERE status='Simulated' AND NOT EXISTS (SELECT 1 FROM staff_order_assignments a WHERE a.order_id=o.id)"),active_staff=rows('SELECT id,staff_code,full_name,branch FROM staff_profiles WHERE active=1 ORDER BY full_name'),unassigned_orders=rows("SELECT id,item_name,quantity,total_cents,created_at FROM orders o WHERE status='Simulated' AND NOT EXISTS (SELECT 1 FROM staff_order_assignments a WHERE a.order_id=o.id) ORDER BY id DESC LIMIT 200"),activity=rows('SELECT a.*,s.full_name,s.staff_code FROM staff_activity a JOIN staff_profiles s ON s.id=a.staff_id ORDER BY a.id DESC LIMIT 50'))
    @app.route('/staff/add',methods=['GET','POST'])
    @app.route('/staff/<int:sid>/edit',methods=['GET','POST'])
    @admin
    def staff_form(sid=None):
        fields=('staff_code','full_name','role','branch','responsibility')
        form=dict.fromkeys(fields,'')
        if sid is not None:
            found=rows('SELECT * FROM staff_profiles WHERE id=?',(sid,))
            if not found: abort(404)
            form=dict(found[0])
        if request.method=='POST':
            form={k:request.form.get(k,'').strip() for k in fields}; form['staff_code']=form['staff_code'].upper()
            if not (re.fullmatch(r'[A-Z0-9_-]{2,24}',form['staff_code']) and 1<=len(form['full_name'])<=80 and form['role'] in STAFF_ROLES and 1<=len(form['branch'])<=80 and len(form['responsibility'])<=160):
                flash('Enter a valid staff ID, fictional name, role and branch. Responsibility may contain up to 160 characters.')
            else:
                try:
                    with conn():
                        vals=tuple(form[k] for k in fields)
                        if sid is None:
                            cur=conn().execute('INSERT INTO staff_profiles(staff_code,full_name,role,branch,responsibility,created_at) VALUES(?,?,?,?,?,?)',vals+(now(),)); staff_log(cur.lastrowid,'Created profile')
                        else:
                            linked=rows('SELECT account_type FROM employee_accounts WHERE staff_id=?',(sid,))
                            if linked and ((form['role']=='Pharmacist')!=(linked[0]['account_type']=='pharmacist')):
                                return go('staff','Linked login type cannot be changed through the profile editor.')
                            conn().execute('UPDATE staff_profiles SET staff_code=?,full_name=?,role=?,branch=?,responsibility=? WHERE id=?',vals+(sid,));staff_log(sid,'Updated profile')
                    return go('staff','Staff profile saved.')
                except sqlite3.IntegrityError: flash('This staff ID is already in use.')
        return render_template('staff_form.html',form=form,sid=sid,roles=STAFF_ROLES,branches=rows('SELECT DISTINCT branch FROM staff_profiles ORDER BY branch'))
    @app.post('/staff/<int:sid>/toggle')
    @admin
    def staff_toggle(sid):
        with conn():
            conn().execute('BEGIN IMMEDIATE'); found=rows('SELECT active FROM staff_profiles WHERE id=?',(sid,))
            if not found: abort(404)
            active=1-found[0]['active'];conn().execute('UPDATE staff_profiles SET active=? WHERE id=?',(active,sid)); staff_log(sid,'Activated profile' if active else 'Deactivated profile')
        return go('staff','Staff status updated. Historical activity retained.')
    @app.post('/staff/assign')
    @admin
    def staff_assign():
        try: sid=int(request.form.get('staff_id','')); oid=int(request.form.get('order_id',''))
        except (ValueError,TypeError): return go('staff','Choose a staff profile and an unassigned simulation.')
        if not (0<sid<2**63 and 0<oid<2**63): return go('staff','Invalid assignment.')
        with conn():
            conn().execute('BEGIN IMMEDIATE')
            profile=rows('SELECT branch FROM staff_profiles WHERE id=? AND active=1',(sid,))
            order=rows("SELECT id FROM orders WHERE id=? AND status='Simulated' AND NOT EXISTS (SELECT 1 FROM staff_order_assignments WHERE order_id=?)",(oid,oid))
            if not profile or not order: return go('staff','Assignment unavailable: use active staff and an unassigned simulation.')
            conn().execute('INSERT INTO staff_order_assignments(order_id,staff_id,branch,assigned_at) VALUES(?,?,?,?)',(oid,sid,profile[0]['branch'],now()));staff_log(sid,'Attributed simulation #'+str(oid))
        return go('staff','Simulation attributed. Performance figures updated.')
    @app.get('/staff/<int:sid>/activity')
    @admin
    def staff_activity_page(sid):
        found=rows('SELECT * FROM staff_profiles WHERE id=?',(sid,))
        if not found: abort(404)
        return render_template('staff_activity.html',profile=found[0],activity=rows('SELECT * FROM staff_activity WHERE staff_id=? ORDER BY id DESC LIMIT 500',(sid,)),assignments=rows('''SELECT o.id,o.item_name,o.quantity,o.total_cents,a.branch,a.assigned_at FROM staff_order_assignments a JOIN orders o ON o.id=a.order_id WHERE a.staff_id=? AND o.status='Simulated' ORDER BY a.assigned_at DESC''',(sid,)))
    @app.route('/analytics')
    @admin
    def analytics():
        days=[(date.today()-timedelta(days=i)).isoformat() for i in range(6,-1,-1)]; data=[]
        for d in days: data.append((d,scalar('SELECT COUNT(*) FROM visits WHERE day=?',(d,)),scalar('SELECT COUNT(*) FROM orders WHERE substr(created_at,1,10)=?',(d,))))
        return render_template('analytics.html',data=data,visitors=scalar('SELECT COUNT(DISTINCT id) FROM visits'),buyers=scalar('SELECT COUNT(DISTINCT user_id) FROM orders'),orders=scalar('SELECT COUNT(*) FROM orders'),revenue=scalar('SELECT COALESCE(SUM(total_cents),0)/100.0 FROM orders'),popular=rows('SELECT item_name,SUM(quantity) FROM orders GROUP BY item_name ORDER BY SUM(quantity) DESC'),maxbar=max([1]+[max(d[1:]) for d in data]))
    @app.route('/feedback',methods=['GET','POST'])
    @member
    def feedback():
        if request.method=='POST':
            category=request.form.get('category',''); comment=request.form.get('comment','').strip()
            try:
                rating=int(request.form.get('rating',''))
                if not (category in ('Navigation','Search','Speed','Accessibility','Other') and 1<=rating<=5 and 1<=len(comment)<=500): raise ValueError
            except (ValueError,AssertionError): return go('feedback','Select a rating/category and enter a short comment.')
            with conn(): conn().execute('INSERT INTO feedback(user_id,category,rating,comment,created_at) VALUES(?,?,?,?,?)',(g.user['id'],category,rating,comment,now()))
            return go('feedback','Feedback saved.')
        return render_template('feedback.html')
    @app.route('/tqm')
    @admin
    def tqm():
        groups=rows('SELECT category,COUNT(*) AS count FROM feedback WHERE rating<=3 GROUP BY category ORDER BY count DESC,category'); total=sum(r['count'] for r in groups); cum=0; pareto=[]
        for r in groups: cum+=r['count'];pareto.append((r['category'],r['count'],round(cum/total*100,1)))
        return render_template('tqm.html',risks=rows('SELECT *,severity*occurrence*detection AS rpn FROM risks ORDER BY rpn DESC'),projects=rows('SELECT * FROM improvements ORDER BY id DESC'),pareto=pareto,feedback=rows('SELECT category,rating,comment,created_at FROM feedback ORDER BY id DESC LIMIT 50'),avg=scalar('SELECT AVG(rating) FROM feedback'))
    @app.post('/tqm/risk')
    @admin
    def risk():
        try:
            title=request.form.get('title','').strip(); action=request.form.get('action','').strip(); s,o,d=[int(request.form.get(k,'')) for k in ('s','o','d')]
            if not (1<=len(title)<=150 and 1<=len(action)<=500 and all(1<=n<=10 for n in (s,o,d))): raise ValueError
        except (ValueError,AssertionError): return go('tqm','Enter a risk, action, and ratings from 1 to 10.')
        with conn(): conn().execute('INSERT INTO risks(title,severity,occurrence,detection,action) VALUES(?,?,?,?,?)',(title,s,o,d,action));log('Added FMEA risk')
        return go('tqm','Risk saved.')
    @app.post('/tqm/pdca')
    @admin
    def pdca():
        vals=[request.form.get(k,'').strip() for k in ('title','baseline','target','owner')]
        if not all(1<=len(v)<=150 for v in vals): return go('tqm','Complete all improvement fields.')
        with conn(): conn().execute("INSERT INTO improvements(title,baseline,target,owner,stage) VALUES(?,?,?,?,'Plan')",vals)
        return go('tqm','Improvement added.')
    @app.post('/tqm/pdca/<int:pid>')
    @admin
    def pdca_stage(pid):
        stage=request.form.get('stage');
        if stage not in ('Plan','Do','Check','Act'): abort(400)
        with conn(): conn().execute('UPDATE improvements SET stage=? WHERE id=?',(stage,pid))
        return go('tqm','Stage updated.')
    @app.route('/settings',methods=['GET','POST'])
    @admin
    def settings():
        if request.method=='POST':
            try:
                t=int(request.form.get('threshold',''))
                if not 0<=t<=1000000: raise ValueError
            except (ValueError,AssertionError): return go('settings','Enter a valid threshold.')
            with conn(): conn().execute("INSERT INTO preferences VALUES('threshold',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(str(t),));log('Changed stock threshold')
            return go('settings','Settings saved.')
        return render_template('settings.html')
    @app.route('/reports')
    @admin
    def reports(): return render_template('reports.html',items=rows('SELECT * FROM audit ORDER BY id DESC LIMIT 100'))
    @app.route('/reports/inventory.xlsx')
    @admin
    def export():
        from openpyxl import Workbook
        wb=Workbook(); ws=wb.active;ws.title='Inventory';ws.append(['ID','Name','Category','Quantity','Price','Expiry','Updated'])
        for r in rows('SELECT id,name,category,quantity,price,expiry_date,last_updated FROM medicines'):
            ws.append(list(r))
            for cell in ws[ws.max_row]:
                if isinstance(cell.value,str): cell.data_type='s'
        b=io.BytesIO();wb.save(b);b.seek(0);return send_file(b,download_name='inventory.xlsx',as_attachment=True,mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    def error(e): return render_template('error.html',error=e),e.code
    import click
    @app.cli.command('create-admin')
    @click.option('--username',prompt=True)
    @click.password_option(confirmation_prompt=True)
    def create_admin(username,password):
        if not re.fullmatch(r'[A-Za-z0-9_.-]{3,32}',username) or not 12<=len(password)<=128: raise click.ClickException('Use 3–32 valid username characters and 12–128 character password.')
        with conn():
            r=rows('SELECT role FROM users WHERE username=?',(username,))
            if r and r[0]['role']!='admin': raise click.ClickException('Username belongs to a member.')
            if r: conn().execute('UPDATE users SET password_hash=?,active=1 WHERE username=?',(generate_password_hash(password),username))
            else: conn().execute("INSERT INTO users(username,password_hash,full_name,role) VALUES(?,?,?,'admin')",(username,generate_password_hash(password),'Administrator'))
        click.echo('Administrator ready.')
    @app.cli.command('seed-demo')
    def seed_demo():
        with conn():
            for i,(cat,qty,price,days) in enumerate([('Tablet',50,12,180),('Capsule',8,25,20),('Syrup',30,40,90),('Other',3,10,-3),('Other',18,15,60)],1):
                name=f'Demo item {i:02}'
                if not rows('SELECT id FROM medicines WHERE name=?',(name,)): conn().execute('INSERT INTO medicines(name,category,quantity,price,expiry_date,last_updated) VALUES(?,?,?,?,?,?)',(name,cat,qty,price,(date.today()+timedelta(days=days)).isoformat(),now()))
        click.echo('Fictional inventory seeded. Register a fictional customer in the website.')
    from review.web import register as register_review
    register_review(app)
    return app

app=create_app()
if __name__=='__main__': app.run(host='127.0.0.1',port=int(os.getenv('PORT','5000')),debug=False)

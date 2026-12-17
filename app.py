"""Pharmacy 2.0 academic simulation. Desktop code is retained separately."""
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
            r=rows('SELECT id,username,full_name,role,active FROM users WHERE id=? AND active=1',(session['user_id'],))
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
        if request.method=='POST':
            username=request.form.get('username','').strip(); pw=request.form.get('password','')
            r=rows('SELECT * FROM users WHERE username=? AND active=1',(username,))
            if r and check_password_hash(r[0]['password_hash'],pw):
                visitor=session.get('visitor',secrets.token_hex(16)); session.clear(); session.update(user_id=r[0]['id'],visitor=visitor); return redirect(url_for('home'))
            flash('Invalid credentials or inactive account.')
        return render_template('auth.html',register=False)
    @app.route('/register',methods=['GET','POST'])
    def register():
        if request.method=='POST':
            name=request.form.get('full_name','').strip(); username=request.form.get('username','').strip(); pw=request.form.get('password','')
            if not 1<=len(name)<=80 or not re.fullmatch(r'[A-Za-z0-9_.-]{3,32}',username) or not 10<=len(pw)<=128 or pw!=request.form.get('confirm'): flash('Use a fictional display name, 3–32 character username and matching password of 10–128 characters.')
            else:
                try:
                    with conn(): conn().execute('INSERT INTO users(username,password_hash,full_name,role) VALUES(?,?,?,?)',(username,generate_password_hash(pw),name,'member'))
                    return go('login','Demo account created. Sign in.')
                except sqlite3.IntegrityError: flash('Username already exists.')
        return render_template('auth.html',register=True)
    @app.post('/logout')
    def logout(): session.clear(); return redirect(url_for('login'))
    @app.route('/')
    def home():
        if not g.user or g.user['role']=='member': return redirect(url_for('catalogue'))
        stats=[('Inventory records',scalar('SELECT COUNT(*) FROM medicines')),('Units in stock',scalar('SELECT COALESCE(SUM(quantity),0) FROM medicines')),('Low stock',scalar('SELECT COUNT(*) FROM medicines WHERE quantity<=?',(threshold(),))),('Expired',scalar('SELECT COUNT(*) FROM medicines WHERE expiry_date<?',(date.today().isoformat(),))),('Demo members',scalar("SELECT COUNT(*) FROM users WHERE role='member'")),('Simulated orders',scalar('SELECT COUNT(*) FROM orders'))]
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
    @app.route('/calendar')
    @admin
    def calendar(): return render_template('calendar.html',items=rows('SELECT * FROM medicines ORDER BY expiry_date'))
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
        sql='SELECT o.id,u.username,o.item_name,o.quantity,o.total_cents/100.0,o.status,o.created_at FROM orders o JOIN users u ON u.id=o.user_id'; args=()
        if g.user['role']!='admin': sql+=' WHERE o.user_id=?';args=(g.user['id'],)
        return render_template('records.html',heading='Simulated orders',headers=['ID','Demo username','Item','Units','Demo total (INR)','Status','Date'],items=rows(sql+' ORDER BY o.id DESC',args))
    @app.route('/customers')
    @admin
    def customers(): return render_template('customers.html',items=rows("SELECT u.id,u.username,u.full_name,u.active,COUNT(o.id) AS orders FROM users u LEFT JOIN orders o ON o.user_id=u.id WHERE u.role='member' GROUP BY u.id ORDER BY u.id DESC"))
    @app.post('/customers/<int:uid>/toggle')
    @admin
    def toggle(uid):
        with conn():
            cur=conn().execute("UPDATE users SET active=1-active WHERE id=? AND role='member'",(uid,));
            if not cur.rowcount: abort(404)
            log('Changed demo account status #'+str(uid))
        return go('customers','Account status updated.')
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
    return app

app=create_app()
if __name__=='__main__': app.run(host='127.0.0.1',port=int(os.getenv('PORT','5000')),debug=False)

"""Flask adapter for the training workflow. Uses existing login and CSRF hooks."""
import csv, io, secrets, sqlite3
from contextlib import closing
from datetime import date, timedelta
from flask import g, abort, render_template, request, redirect, url_for, flash, Response, send_file
import click
from werkzeug.security import generate_password_hash
from . import core

LABELS={'overview':'Review workspace','master':'Product master','purchase':'Supplier & purchase','inventory':'Batch inventory','requests':'Verification & allocation','billing':'Billing, delivery & returns','quality':'Quality & evidence','access':'Roles & access'}
DEST={**dict.fromkeys(('product_add','product_edit','product_archive'),'master'),**dict.fromkeys(('supplier_add','supplier_edit','supplier_archive','po_create','po_approve','po_ack','po_cancel','receive'),'purchase'),**dict.fromkeys(('adjust','count','condition'),'inventory'),**dict.fromkeys(('request','verify','allocate','cancel_request'),'requests'),**dict.fromkeys(('bill','pay','assign_delivery','deliver','return_request','settle_return'),'billing'),**dict.fromkeys(('assign_role','maintenance'),'access'),'pdca_note':'quality'}
ROLE_LABELS={'admin':'Administrator','pharmacist':'Pharmacist (demo)','cashier':'Cashier','inventory':'Inventory manager','supplier':'Supplier','customer':'Customer','delivery':'Delivery agent'}

def register(app):
    core.initialize(app.config['DATABASE'])
    def db(): return core.connect(app.config['DATABASE'])
    def uid(): return g.user['id'] if getattr(g,'user',None) else None
    @app.context_processor
    def review_context():
        r=None
        if uid():
            with closing(db()) as c: r=core.role_for(c,uid())
        return {'review_role':r,'review_role_label':ROLE_LABELS.get(r,''),'review_token':lambda:secrets.token_urlsafe(24)}
    @app.get('/review')
    @app.get('/review/<section>')
    def review_page(section='overview'):
        if not uid(): return redirect(url_for('login'))
        with closing(db()) as c:
            actor=uid(); role=core.role_for(c,actor)
            if role not in core.SECTIONS.get(section,()): abort(403)
            get=lambda q,a=():core.allrows(c,q,a)
            ctx={'section':section,'role':role,'nav':[(k,LABELS[k]) for k,v in core.SECTIONS.items() if role in v],'labels':ROLE_LABELS,'perms':core.PERMS,'today':date.today().isoformat(),'maintenance':core.scalar(c,"SELECT COALESCE((SELECT value FROM rv_settings WHERE key='maintenance'),'0')")=='1'}
            if section=='overview':
                if role=='admin': ctx['metrics']=core.metrics(c)
                elif role=='customer': ctx['own_count']=core.scalar(c,'SELECT COUNT(*) FROM rv_requests WHERE customer_id=?',(actor,))
                elif role=='supplier': ctx['own_count']=core.scalar(c,'SELECT COUNT(*) FROM rv_po p JOIN rv_suppliers s ON s.id=p.supplier_id WHERE s.user_id=?',(actor,))
                elif role=='delivery': ctx['own_count']=core.scalar(c,'SELECT COUNT(*) FROM rv_deliveries WHERE agent_id=?',(actor,))
            if section in ('master','purchase','requests') and role!='supplier':
                ctx['products']=get('SELECT * FROM rv_products ORDER BY active DESC,code') if section=='master' else get('SELECT * FROM rv_products WHERE active=1 AND restricted=0 ORDER BY code')
            if section=='purchase':
                if role=='supplier':
                    ctx['purchase']=get('''SELECT p.*,s.name supplier,m.name product,g.reference grn FROM rv_po p JOIN rv_suppliers s ON s.id=p.supplier_id JOIN rv_products m ON m.id=p.product_id LEFT JOIN rv_grn g ON g.po_id=p.id WHERE s.user_id=? AND p.status!='Pending' ORDER BY p.id DESC''',(actor,))
                else:
                    ctx['suppliers']=get('SELECT s.*,u.username FROM rv_suppliers s LEFT JOIN users u ON u.id=s.user_id ORDER BY active DESC,code')
                    ctx['supplier_users']=[u for u in get('SELECT id,username FROM users WHERE active=1 ORDER BY username') if core.role_for(c,u['id'])=='supplier']
                    ctx['purchase']=get('''SELECT p.*,s.name supplier,m.name product,g.reference grn FROM rv_po p JOIN rv_suppliers s ON s.id=p.supplier_id JOIN rv_products m ON m.id=p.product_id LEFT JOIN rv_grn g ON g.po_id=p.id ORDER BY p.id DESC''')
            if section=='inventory':
                ctx['batches']=get('SELECT b.*,m.name product,m.code product_code,g.reference grn FROM rv_batches b JOIN rv_products m ON m.id=b.product_id JOIN rv_grn g ON g.id=b.grn_id ORDER BY b.expiry,b.id')
                ctx['reorder']=get("SELECT p.id,p.name,p.reorder,COALESCE(SUM(CASE WHEN b.hold=0 AND b.expiry>date('now') THEN b.quantity ELSE 0 END),0) AS available FROM rv_products p LEFT JOIN rv_batches b ON b.product_id=p.id WHERE p.active=1 AND p.restricted=0 GROUP BY p.id HAVING available<=p.reorder ORDER BY available")
                ctx['movements']=get('SELECT v.*,b.code batch,u.username FROM rv_movements v JOIN rv_batches b ON b.id=v.batch_id JOIN users u ON u.id=v.actor ORDER BY v.id DESC LIMIT 100')
                ctx['counts']=get('SELECT x.*,b.code batch FROM rv_counts x JOIN rv_batches b ON b.id=x.batch_id ORDER BY x.id DESC LIMIT 100')
                ctx['conditions']=get('SELECT x.*,b.code batch FROM rv_conditions x JOIN rv_batches b ON b.id=x.batch_id ORDER BY x.id DESC LIMIT 100')
            if section in ('requests','billing'):
                q='''SELECT r.*,m.name product,b.id bill_id,b.total,p.amount paid,dl.agent_id,dl.completed_at,rt.reason return_reason,rt.amount refund,rt.status return_status FROM rv_requests r JOIN rv_products m ON m.id=r.product_id LEFT JOIN rv_bills b ON b.request_id=r.id LEFT JOIN rv_payments p ON p.bill_id=b.id LEFT JOIN rv_deliveries dl ON dl.request_id=r.id LEFT JOIN rv_returns rt ON rt.request_id=r.id'''
                args=()
                if role=='customer': q+=' WHERE r.customer_id=?'; args=(actor,)
                elif role=='delivery': q+=' WHERE dl.agent_id=?'; args=(actor,)
                if role in ('admin','cashier') and section=='billing': ctx['agents']=[u for u in get('SELECT id,username FROM users WHERE active=1 ORDER BY username') if core.role_for(c,u['id'])=='delivery']
                ctx['requests']=get(q+' ORDER BY r.id DESC',args)
                if role in ('admin','pharmacist') and section=='requests': ctx['allocations']=get('SELECT a.*,b.code batch,b.expiry FROM rv_allocations a JOIN rv_batches b ON b.id=a.batch_id ORDER BY a.id DESC LIMIT 100')
            if section=='quality':
                ctx['metrics']=core.metrics(c); ctx['audit']=get('SELECT a.*,u.username FROM rv_audit a JOIN users u ON u.id=a.actor ORDER BY a.id DESC LIMIT 150')
                group=get("SELECT detail,COUNT(*) n FROM rv_audit WHERE result='Blocked' GROUP BY detail ORDER BY n DESC,detail"); total=sum(r['n'] for r in group); running=0; pareto=[]
                for r in group: running+=r['n'];pareto.append({'cause':r['detail'],'n':r['n'],'cum':round(100*running/total,1)})
                ctx['pareto']=pareto; ctx['pareto_max']=max([1]+[r['n'] for r in group]); ctx['pdca']=get('SELECT * FROM rv_pdca ORDER BY id DESC')
                ctx['performance']=get("SELECT u.username,COUNT(a.id) attempts,SUM(CASE WHEN a.result='Accepted' THEN 1 ELSE 0 END) accepted FROM rv_audit a JOIN users u ON u.id=a.actor GROUP BY a.actor ORDER BY accepted DESC")
            if section=='access':
                ctx['employees']=get("SELECT u.id,u.username,u.full_name,e.account_type,s.staff_code,r.role FROM users u JOIN employee_accounts e ON e.user_id=u.id JOIN staff_profiles s ON s.id=e.staff_id LEFT JOIN rv_roles r ON r.user_id=u.id WHERE u.active=1 AND e.status='approved' AND s.active=1 ORDER BY u.username")
                ctx['assignable']=core.ASSIGNABLE
            return render_template('review_workflow.html',**ctx)
    @app.post('/review/action/<action>')
    def review_action(action):
        if not uid(): return redirect(url_for('login'))
        if action not in DEST: abort(404)
        with closing(db()) as c:
            role=core.role_for(c,uid())
            if role not in core.PERMS[action]: abort(403)
            try: flash(core.execute(c,uid(),action,request.form,request.form.get('token','')))
            except core.RuleError as e: flash('Blocked: '+str(e))
            except sqlite3.OperationalError: flash('Database temporarily unavailable. No confirmed change; reload and check records.')
            section=DEST[action]
            if role not in core.SECTIONS[section]: section='overview'
            return redirect(url_for('review_page',section=section))
    @app.get('/review/design')
    def review_design():
        from pathlib import Path
        with closing(db()) as c:
            if core.role_for(c,uid())!='admin': abort(403)
        return send_file(Path(__file__).resolve().parents[1]/'docs/review_report.html',mimetype='text/html')
    @app.get('/review/evidence.csv')
    def review_export():
        with closing(db()) as c:
            if core.role_for(c,uid())!='admin': abort(403)
            s=io.StringIO(); w=csv.writer(s); w.writerow(['Time (UTC)','Actor ID','Action','Detail','Result','Elapsed ms'])
            for r in core.allrows(c,'SELECT created_at,actor,action,detail,result,elapsed_ms FROM rv_audit ORDER BY id'):
                w.writerow([("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v) for v in r])
            return Response(s.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=review_audit.csv'})
    @app.cli.command('review-demo')
    def review_demo():
        """Create fictional role accounts and training master records, no default passwords."""
        with closing(db()) as c:
            with c:
                c.execute('BEGIN IMMEDIATE')
                actors={}
                new=[]
                for role in ('pharmacist','cashier','inventory','supplier','customer','delivery'):
                    username='rv_demo_'+role
                    found=c.execute('SELECT id FROM users WHERE username=?',(username,)).fetchone()
                    if found:
                        if core.role_for(c,found['id'])!=role: raise click.ClickException('Existing demo username has an unexpected role; no changes saved.')
                        actors[role]=found['id'];continue
                    pw=secrets.token_urlsafe(18); u=c.execute("INSERT INTO users(username,password_hash,full_name,role,active) VALUES(?,?,?,'member',1)",(username,generate_password_hash(pw),'Demo '+ROLE_LABELS[role])).lastrowid; actors[role]=u; new.append((username,pw))
                    if role!='customer':
                        staffcode='RV_'+role.upper(); kind='pharmacist' if role=='pharmacist' else 'staff'
                        sid=c.execute('INSERT INTO staff_profiles(staff_code,full_name,role,branch,responsibility,created_at) VALUES(?,?,?,?,?,?)',(staffcode,'Demo '+ROLE_LABELS[role], 'Pharmacist' if kind=='pharmacist' else 'Pharmacy technician','Training branch',ROLE_LABELS[role],core.stamp())).lastrowid
                        c.execute("INSERT INTO employee_accounts(user_id,account_type,staff_code,branch,status,staff_id,requested_at,reviewed_at,reviewed_by) VALUES(?,?,?,?,'approved',?,?,?,'demo setup')",(u,kind,staffcode,'Training branch',sid,core.stamp(),core.stamp()))
                        if role in core.ASSIGNABLE: c.execute('INSERT INTO rv_roles VALUES(?,?)',(u,role))
                c.execute("INSERT OR IGNORE INTO rv_products(code,name,price,reorder,verification,restricted) VALUES('RV-A','Training item A',12,10,1,0),('RV-B','Training item B',8,5,0,0),('RV-LOCK','Training item locked',0,0,1,1)")
                c.execute("INSERT OR IGNORE INTO rv_suppliers(code,name,user_id) VALUES('RV-S','Demo supplier A',?)",(actors['supplier'],))
            click.echo('Training master ready. New credentials shown once; do not commit or share publicly.')
            for name,pw in new: click.echo(f'{name}: {pw}')
            if not new: click.echo('Demo accounts already exist; passwords unchanged.')
    @app.cli.command('review-backup')
    @click.argument('destination',type=click.Path())
    def review_backup(destination):
        """SQLite online backup; never overwrites an existing file."""
        from pathlib import Path
        target=Path(destination)
        if target.exists(): raise click.ClickException('Destination exists; choose a new backup filename.')
        if not target.parent.exists(): raise click.ClickException('Backup folder does not exist.')
        try:
            with closing(db()) as source, closing(sqlite3.connect(target)) as dest: source.backup(dest)
        except Exception:
            if target.exists(): target.unlink()
            raise
        click.echo('Backup created. Store privately and restore only with server stopped.')

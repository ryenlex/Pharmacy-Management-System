'use strict';
const $=(s)=>document.querySelector(s), $$=(s)=>[...document.querySelectorAll(s)];
const get=(k,d)=>{try{return localStorage.getItem(k)||d}catch{return d}}, put=(k,v)=>{try{localStorage.setItem(k,v)}catch{}};
const theme=(v)=>{document.documentElement.dataset.theme=v;put('pharmacy-theme',v);if($('#theme-select'))$('#theme-select').value=v};
const accent=(v)=>{document.documentElement.dataset.accent=v;put('pharmacy-accent',v);if($('#accent-select'))$('#accent-select').value=v};
theme(get('pharmacy-theme','light'));accent(get('pharmacy-accent','teal'));
$('#theme')?.addEventListener('click',()=>theme(document.documentElement.dataset.theme==='dark'?'light':'dark'));
$('#theme-select')?.addEventListener('change',e=>theme(e.target.value));$('#accent-select')?.addEventListener('change',e=>accent(e.target.value));
$('#menu')?.addEventListener('click',()=>{const open=$('#sidebar').classList.toggle('open');$('#menu').setAttribute('aria-expanded',String(open))});
$$('form[data-confirm]').forEach(f=>f.addEventListener('submit',e=>{if(!confirm(f.dataset.confirm))e.preventDefault()}));
if($('#calendar')){const el=$('#calendar'),items=JSON.parse(el.dataset.items),dt=new Date();dt.setDate(1);function draw(){el.replaceChildren();$('#month-title').textContent=dt.toLocaleDateString(undefined,{month:'long',year:'numeric'});const add=(text,cls)=>{const n=document.createElement('div');n.textContent=text;n.className=cls;el.append(n);return n};['Sun','Mon','Tue','Wed','Thu','Fri','Sat'].forEach(s=>add(s,'day'));for(let i=0;i<dt.getDay();i++)add('','day');let y=dt.getFullYear(),m=dt.getMonth();for(let d=1;d<=new Date(y,m+1,0).getDate();d++){const key=`${y}-${String(m+1).padStart(2,'0')}-${String(d).padStart(2,'0')}`,n=items.filter(x=>x===key).length,cell=add(d,'day'+(n?' has':''));if(n){const sm=document.createElement('small');sm.textContent=`${n} expiry`;cell.append(sm)}}}$('#prev-month').onclick=()=>{dt.setMonth(dt.getMonth()-1);draw()};$('#next-month').onclick=()=>{dt.setMonth(dt.getMonth()+1);draw()};draw()}
if($('#fishsvg')){const heads=$$('.fish-label'),causes=$$('.fish-input');function fish(){heads.forEach((h,i)=>{$('#fh'+i).textContent=h.value;$('#fc'+i).textContent=causes[i].value;put('fishhead'+i,h.value);put('fishcause'+i,causes[i].value)})}heads.forEach((h,i)=>{h.value=get('fishhead'+i,h.value);causes[i].value=get('fishcause'+i,causes[i].value);h.addEventListener('input',fish);causes[i].addEventListener('input',fish)});fish()}
function rpn(){if($('#rpn-result'))$('#rpn-result').textContent=$$('.rpn').every(x=>x.checkValidity()&&x.value!=='')?$$('.rpn').reduce((a,x)=>a*Number(x.value),1):'Invalid'}$$('.rpn').forEach(x=>x.addEventListener('input',rpn));rpn();
function qfd(){const out=[0,0,0];$$('#qfd-table tbody tr').forEach(r=>{const imp=r.querySelector('.importance');if(imp.checkValidity())r.querySelectorAll('.relation').forEach((x,i)=>out[i]+=Number(imp.value)*Number(x.value))});$$('.qscore').forEach((x,i)=>x.textContent=out[i])}if($('#qfd-table')){$('#qfd-table').addEventListener('input',qfd);qfd()}
function costs(){if(!$('#coq-result'))return;$('#coq-result').textContent=$$('.coq').every(x=>x.checkValidity()&&x.value!=='')?$$('.coq').reduce((a,x)=>a+Number(x.value),0).toFixed(2):'Invalid';const b=Number($('#baseline').value),v=Number($('#improved').value);$('#bench-result').textContent=b>0&&v>=0&&$('#improved').value!==''?((b-v)/b*100).toFixed(1)+'%':'Invalid'}$$('.coq,#baseline,#improved').forEach(x=>x.addEventListener('input',costs));costs();

// Account type controls; server independently validates every registration.
if ($('#employee-fields')) {
  const updateAccountType=()=>{
    const kind=document.querySelector('input[name="account_type"]:checked')?.value;
    const employee=kind==='staff'||kind==='pharmacist';
    const fields=$('#employee-fields'); fields.hidden=!employee;
    fields.querySelectorAll('input').forEach(el=>{el.required=employee;el.disabled=!employee});
    $('#account-form input[name="password"]').minLength=employee?12:10;
    $('#password-rule').textContent=employee?'Employee passwords must contain at least 12 characters.':'Customer passwords must contain at least 10 characters.';
    $('#account-submit').textContent=employee?'Submit registration request':'Create account';
  };
  $$('input[name="account_type"]').forEach(el=>el.addEventListener('change',updateAccountType));updateAccountType();
}

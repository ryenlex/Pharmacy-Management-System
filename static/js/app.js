'use strict';
const $ = (s, scope=document) => scope.querySelector(s);
const $$ = (s, scope=document) => [...scope.querySelectorAll(s)];
const get = (k, d) => { try { return localStorage.getItem(k) || d; } catch { return d; } };
const put = (k, v) => { try { localStorage.setItem(k, v); } catch {} };

function applyTheme(v) {
  document.documentElement.dataset.theme = v;
  put('pharmacy-theme', v);
  $('#theme-select') && ($('#theme-select').value = v);
}
function applyAccent(v) {
  document.documentElement.dataset.accent = v;
  put('pharmacy-accent', v);
  $('#accent-select') && ($('#accent-select').value = v);
}
applyTheme(get('pharmacy-theme', 'light'));
applyAccent(get('pharmacy-accent', 'teal'));
$('#theme')?.addEventListener('click', () => applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'));
$('#theme-select')?.addEventListener('change', e => applyTheme(e.target.value));
$('#accent-select')?.addEventListener('change', e => applyAccent(e.target.value));
$('#menu')?.addEventListener('click', () => {
  const open = $('#sidebar').classList.toggle('open');
  $('#menu').setAttribute('aria-expanded', String(open));
});

// Confirm dialog for dangerous actions.
const confirmDialog = $('#confirm-dialog');
let pendingForm = null;
if (confirmDialog) {
  const msg = $('#confirm-message');
  const title = $('#confirm-title');
  const ok = $('#confirm-ok');
  $$('form[data-confirm]').forEach(form => {
    form.addEventListener('submit', event => {
      event.preventDefault();
      pendingForm = form;
      title.textContent = form.dataset.confirmTitle || 'Confirm action';
      msg.textContent = form.dataset.confirm || 'Are you sure?';
      ok.textContent = form.dataset.confirmYes || 'Continue';
      ok.className = form.dataset.confirmClass || '';
      confirmDialog.showModal();
    });
  });
  confirmDialog.addEventListener('close', () => {
    if (confirmDialog.returnValue === 'ok' && pendingForm) pendingForm.submit();
    pendingForm = null;
  });
}

// Expandable expiry + event calendar.
if ($('#calendar')) {
  const el = $('#calendar');
  const expiries = JSON.parse(el.dataset.expiries || '[]');
  const events = JSON.parse(el.dataset.events || '[]');
  const today = el.dataset.today || new Date().toISOString().slice(0, 10);
  const current = new Date(today);
  current.setDate(1);
  let selectedDate = today;

  const pad = n => String(n).padStart(2, '0');
  const keyOf = (y, m, d) => `${y}-${pad(m + 1)}-${pad(d)}`;
  const fmtMonth = d => d.toLocaleDateString(undefined, { month: 'long', year: 'numeric' });
  const fmtDay = iso => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'short' });

  function itemsFor(dateKey) {
    const ex = expiries.filter(x => x.expiry_date === dateKey).map(x => ({ type: 'Expiry', title: x.name, details: `${x.category} · ${x.quantity} units`, tone: 'expiry' }));
    const ev = events.filter(x => x.event_date === dateKey).map(x => ({ type: x.event_type || 'Task', title: x.title, details: x.details || '', tone: 'event' }));
    return [...ex, ...ev];
  }

  function renderDayPanel() {
    $('#selected-date-label').textContent = selectedDate === today ? 'Today' : 'Selected date';
    $('#selected-date-title').textContent = fmtDay(selectedDate);
    $('#event-date-input') && ($('#event-date-input').value = selectedDate);
    const list = $('#day-items');
    const rows = itemsFor(selectedDate);
    $('#selected-day-count').textContent = `${rows.length} item${rows.length === 1 ? '' : 's'}`;
    list.replaceChildren();
    if (!rows.length) {
      const empty = document.createElement('p');
      empty.textContent = 'No expiry items or planned events on this date.';
      list.append(empty);
      return;
    }
    rows.forEach(row => {
      const card = document.createElement('article');
      card.className = 'day-card';
      card.innerHTML = `<span class="tag ${row.tone === 'expiry' ? 'warn' : ''}">${row.type}</span><h3>${row.title}</h3><p>${row.details || 'No details added.'}</p>`;
      list.append(card);
    });
  }

  function drawCalendar() {
    el.replaceChildren();
    $('#month-title').textContent = fmtMonth(current);
    ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].forEach(name => {
      const head = document.createElement('div');
      head.className = 'calendar-head';
      head.textContent = name;
      el.append(head);
    });

    const year = current.getFullYear();
    const month = current.getMonth();
    const startDay = current.getDay();
    const totalDays = new Date(year, month + 1, 0).getDate();
    const prevTotal = new Date(year, month, 0).getDate();

    for (let i = 0; i < startDay; i++) {
      const d = prevTotal - startDay + i + 1;
      const cell = document.createElement('button');
      cell.type = 'button';
      cell.className = 'calendar-day muted';
      cell.innerHTML = `<span class="date-no">${d}</span>`;
      el.append(cell);
    }

    for (let day = 1; day <= totalDays; day++) {
      const dateKey = keyOf(year, month, day);
      const rows = itemsFor(dateKey);
      const expiryCount = rows.filter(x => x.tone === 'expiry').length;
      const eventCount = rows.filter(x => x.tone === 'event').length;
      const cell = document.createElement('button');
      cell.type = 'button';
      cell.className = 'calendar-day';
      if (dateKey === today) cell.classList.add('today');
      if (dateKey === selectedDate) cell.classList.add('selected');
      cell.innerHTML = `<span class="date-no">${day}</span><div class="calendar-badges"></div>`;
      const badges = $('.calendar-badges', cell);
      if (expiryCount) {
        const pill = document.createElement('span');
        pill.className = 'calendar-pill expiry';
        pill.textContent = `${expiryCount} expiry`;
        badges.append(pill);
      }
      if (eventCount) {
        const pill = document.createElement('span');
        pill.className = 'calendar-pill event';
        pill.textContent = `${eventCount} event`;
        badges.append(pill);
      }
      cell.addEventListener('click', () => {
        selectedDate = dateKey;
        drawCalendar();
        renderDayPanel();
      });
      el.append(cell);
    }
  }

  $('#prev-month').onclick = () => { current.setMonth(current.getMonth() - 1); drawCalendar(); };
  $('#next-month').onclick = () => { current.setMonth(current.getMonth() + 1); drawCalendar(); };
  drawCalendar();
  renderDayPanel();
}

// TQM helpers.
if ($('#fishsvg')) {
  const heads = $$('.fish-label'), causes = $$('.fish-input');
  function fish() {
    heads.forEach((h, i) => {
      $('#fh' + i).textContent = h.value;
      $('#fc' + i).textContent = causes[i].value;
      put('fishhead' + i, h.value);
      put('fishcause' + i, causes[i].value);
    });
  }
  heads.forEach((h, i) => {
    h.value = get('fishhead' + i, h.value);
    causes[i].value = get('fishcause' + i, causes[i].value);
    h.addEventListener('input', fish);
    causes[i].addEventListener('input', fish);
  });
  fish();
}
function rpn() {
  if (!$('#rpn-result')) return;
  $('#rpn-result').textContent = $$('.rpn').every(x => x.checkValidity() && x.value !== '') ? $$('.rpn').reduce((a, x) => a * Number(x.value), 1) : 'Invalid';
}
$$('.rpn').forEach(x => x.addEventListener('input', rpn));
rpn();
function qfd() {
  const out = [0, 0, 0];
  $$('#qfd-table tbody tr').forEach(r => {
    const imp = r.querySelector('.importance');
    if (imp && imp.checkValidity()) r.querySelectorAll('.relation').forEach((x, i) => out[i] += Number(imp.value) * Number(x.value));
  });
  $$('.qscore').forEach((x, i) => x.textContent = out[i]);
}
if ($('#qfd-table')) { $('#qfd-table').addEventListener('input', qfd); qfd(); }
function costs() {
  if (!$('#coq-result')) return;
  $('#coq-result').textContent = $$('.coq').every(x => x.checkValidity() && x.value !== '') ? $$('.coq').reduce((a, x) => a + Number(x.value), 0).toFixed(2) : 'Invalid';
  const b = Number($('#baseline').value), v = Number($('#improved').value);
  $('#bench-result').textContent = b > 0 && v >= 0 && $('#improved').value !== '' ? ((b - v) / b * 100).toFixed(1) + '%' : 'Invalid';
}
$$('.coq,#baseline,#improved').forEach(x => x.addEventListener('input', costs));
costs();

// Account type controls.
if ($('#employee-fields')) {
  const updateAccountType = () => {
    const kind = document.querySelector('input[name="account_type"]:checked')?.value;
    const employee = kind === 'staff' || kind === 'pharmacist';
    const fields = $('#employee-fields');
    fields.hidden = !employee;
    fields.querySelectorAll('input').forEach(el => { el.required = employee; el.disabled = !employee; });
    $('#account-form input[name="password"]').minLength = employee ? 12 : 10;
    $('#password-rule').textContent = employee ? 'Employee passwords must contain at least 12 characters.' : 'Customer passwords must contain at least 10 characters.';
    $('#account-submit').textContent = employee ? 'Submit registration request' : 'Create account';
  };
  $$('input[name="account_type"]').forEach(el => el.addEventListener('change', updateAccountType));
  updateAccountType();
}

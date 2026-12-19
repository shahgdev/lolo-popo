/* Liv Copilot front end: hash router, chat, admin tables, dashboard. No framework. */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const pkr = n => 'PKR ' + Math.round(Number(n) || 0).toLocaleString();
const icon = id => `<svg class="i"><use href="#i-${id}"/></svg>`;

let META = null;
let session = '';

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  if (res.status === 204) return null;
  let data = null;
  try { data = await res.json(); } catch { /* non-JSON */ }
  if (!res.ok) throw new Error((data && data.detail) || `Request failed (${res.status})`);
  return data;
}
const send = (path, method, body) => api(path, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

function toast(text, bad = false) {
  const t = document.createElement('div');
  t.className = 'toast' + (bad ? ' bad' : '');
  t.textContent = text;
  $('#toasts').appendChild(t);
  setTimeout(() => t.remove(), 3200);
}

/* ---------------- router ---------------- */
const TABLE_VIEWS = ['customers', 'merchants', 'offers'];
function route() {
  const name = (location.hash.replace('#/', '') || 'copilot').split('?')[0];
  const view = TABLE_VIEWS.includes(name) ? 'table' : name;
  if (!$('#v-' + view)) { location.hash = '#/copilot'; return; }
  $$('.view').forEach(v => v.classList.toggle('on', v.id === 'v-' + view));
  $$('nav.menu a').forEach(a => {
    if (a.getAttribute('href') === '#/' + name) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
  if (name === 'dashboard') loadDashboard();
  if (name === 'rewards') loadRewards();
  if (TABLE_VIEWS.includes(name)) loadTable(name);
  if (name === 'copilot') refreshMember();
}
window.addEventListener('hashchange', route);

/* ---------------- copilot ---------------- */
const log = $('#log');
function scrollDown() { log.scrollTop = log.scrollHeight; }
function bubble(cls, text, img) {
  const d = document.createElement('div');
  d.className = 'msg ' + cls;
  if (img) { const i = new Image(); i.src = img; i.alt = 'Bill photo'; d.appendChild(i); }
  d.appendChild(document.createTextNode(text || ''));
  log.appendChild(d); scrollDown(); return d;
}
function customer() { const o = $('#who').selectedOptions[0]; return o ? JSON.parse(o.dataset.c) : null; }

function paintMember(c, bump = false) {
  if (!c) return;
  $('#mAvatar').textContent = c.name.trim()[0] || '?';
  $('#mName').textContent = c.name;
  $('#mMeta').innerHTML = `<span class="tier ${esc(c.tier)}">${esc(c.tier)}</span> &nbsp;${esc(c.area)}, ${esc(c.city)}`;
  $('#mPts').textContent = Number(c.points).toLocaleString();
  $('#mTags').innerHTML = (c.interests || []).map(t => `<span class="chip">${esc(t)}</span>`).join('') || '<span class="hint">None yet</span>';
  if (bump) { const p = $('#mPoints'); p.classList.remove('bump'); void p.offsetWidth; p.classList.add('bump'); }
}

async function loadCustomers(keep) {
  const list = await api('/api/customers');
  const sel = $('#who');
  const prev = keep || sel.value;
  sel.innerHTML = '';
  for (const c of list) {
    const o = document.createElement('option');
    o.value = c.id; o.textContent = `${c.name} · ${c.tier}`; o.dataset.c = JSON.stringify(c);
    sel.appendChild(o);
  }
  if (list.some(c => c.id === prev)) sel.value = prev;
  return list;
}
async function refreshMember() {
  const id = $('#who').value;
  await loadCustomers(id);
  paintMember(customer());
}
function greet() {
  const c = customer();
  session = ''; log.innerHTML = '';
  if (!c) { bubble('bot', 'No members yet. Add one on the Customers page.'); return; }
  paintMember(c);
  bubble('bot', `Salaam ${c.name.split(' ')[0]}! I'm your Liv Copilot.\nAsk me for deals, or attach a bill photo to earn points.`);
}
$('#who').addEventListener('change', greet);
$('#newChat').addEventListener('click', greet);

function renderTrace(trace) {
  for (const t of trace) {
    if (t.tool === 'give_reward') {
      const s = document.createElement('div');
      s.className = 'stamp' + (t.result.ok ? '' : ' no');
      s.innerHTML = t.result.ok
        ? `<big>+${esc(t.result.points_added)}</big><div>points earned<br><small>${esc(t.result.merchant)} · ${esc(t.result.rate)}</small></div>`
        : `<big>✕</big><div>Not rewarded<br><small>${esc((t.result.reasons || []).join('; '))}</small></div>`;
      log.appendChild(s);
    }
    if (t.tool === 'validate_bill' && !t.result.valid && !trace.some(x => x.tool === 'give_reward')) {
      const s = document.createElement('div');
      s.className = 'stamp no';
      s.innerHTML = `<big>✕</big><div>Bill rejected<br><small>${esc(t.result.reasons.join('; '))}</small></div>`;
      log.appendChild(s);
    }
    if (t.tool === 'search_offers' && Array.isArray(t.result) && t.result.length) {
      const g = document.createElement('div'); g.className = 'offers';
      g.innerHTML = t.result.map(o => `<div class="offer"><div class="t">${esc(o.title)}</div>
        <div class="m">${esc(o.merchant)} · ${esc(o.area)}, ${esc(o.city)}</div>
        <div class="m"><span class="tier ${esc(o.tier)}">${esc(o.tier)}</span> &nbsp;${esc(o.valid_days.length === 7 ? 'every day' : o.valid_days.join(' '))}</div>
        <div class="s">Save ~${pkr(o.estimated_saving_pkr)}</div></div>`).join('');
      log.appendChild(g);
    }
  }
  if (trace.length) {
    const s = document.createElement('div'); s.className = 'steps';
    s.innerHTML = `<span>Agent steps:</span>${trace.map(t => `<code>${esc(t.tool)}</code>`).join('<span>→</span>')}
      <details><summary>Show tool data</summary><pre></pre></details>`;
    $('pre', s).textContent = JSON.stringify(trace, null, 2);
    log.appendChild(s);
  }
  scrollDown();
}

let pendingFile = null;
function setFile(f) {
  pendingFile = f || null;
  $('#attach').classList.toggle('has', !!pendingFile);
  if (pendingFile) $('#q').placeholder = `Bill attached: ${pendingFile.name}. Press send.`;
  else $('#q').placeholder = 'Ask anything, or attach a bill photo…';
}
$('#file').addEventListener('change', e => setFile(e.target.files[0]));
$('#attach .icon-btn').addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('#file').click(); } });
const box = $('#chatbox');
['dragenter', 'dragover'].forEach(ev => box.addEventListener(ev, e => { e.preventDefault(); box.classList.add('drop'); }));
['dragleave', 'drop'].forEach(ev => box.addEventListener(ev, e => { e.preventDefault(); box.classList.remove('drop'); }));
box.addEventListener('drop', e => { const f = e.dataTransfer.files[0]; if (f && f.type.startsWith('image/')) setFile(f); });

$$('#prompts button').forEach(b => b.addEventListener('click', () => { $('#q').value = b.textContent; $('#composer').requestSubmit(); }));
$$('[data-sample]').forEach(b => b.addEventListener('click', async () => {
  try {
    const blob = await (await fetch('/samples/' + b.dataset.sample)).blob();
    if (!blob.type.startsWith('image/')) throw new Error();
    setFile(new File([blob], b.dataset.sample, { type: blob.type }));
    $('#composer').requestSubmit();
  } catch { toast('Sample bills missing. Run scripts/make_sample_bills.py', true); }
}));

$('#composer').addEventListener('submit', async e => {
  e.preventDefault();
  const c = customer(); if (!c) return;
  const q = $('#q').value.trim(), file = pendingFile;
  if (!q && !file) return;
  bubble('me', q || 'Scan this bill', file ? URL.createObjectURL(file) : null);
  const fd = new FormData();
  fd.append('customer_id', c.id); fd.append('message', q); fd.append('session_id', session);
  if (file) fd.append('image', file);
  $('#q').value = ''; setFile(null); $('#file').value = '';
  $('#send').disabled = true;
  const wait = document.createElement('div'); wait.className = 'msg bot';
  wait.innerHTML = '<span class="typing" aria-label="Thinking"><i></i><i></i><i></i></span>';
  log.appendChild(wait); scrollDown();
  const started = performance.now();
  try {
    const data = await api('/api/chat', { method: 'POST', body: fd });
    wait.remove();
    session = data.session_id;
    bubble('bot', data.reply);
    renderTrace(data.trace);
    const before = c.points;
    const opt = $('#who').selectedOptions[0];
    opt.dataset.c = JSON.stringify(data.customer);
    paintMember(data.customer, data.customer.points !== before);
    if (data.model) $('#modelName').textContent = `${data.model} · ${((performance.now() - started) / 1000).toFixed(1)}s`;
  } catch (err) {
    wait.remove(); bubble('err', err.message);
  } finally { $('#send').disabled = false; $('#q').focus(); }
});

/* ---------------- dashboard ---------------- */
async function loadDashboard() {
  const d = await api('/api/dashboard');
  $('#kpis').innerHTML = [
    ['Members', d.customers.toLocaleString(), true], ['Merchants', d.merchants], ['Live offers', d.offers],
    ['Bills scanned', d.bills_scanned], ['Points awarded', d.points_awarded.toLocaleString()],
    ['Saved · 90 days', pkr(d.saved_pkr_90d)],
  ].map(([k, v, hot]) => `<div class="kpi ${hot ? 'hot' : 'neu'}"><small>${k}</small><big>${esc(v)}</big></div>`).join('');
  const total = Object.values(d.tiers).reduce((a, b) => a + b, 0) || 1;
  const colors = { classic: '#a8a8ad', gold: '#fbbf24', platinum: '#ff2d2d' };
  $('#tierSplit').innerHTML = Object.entries(d.tiers).map(([t, n]) =>
    n ? `<div style="flex:${n};background:${colors[t]}" title="${t}: ${n}">${n}</div>` : '').join('');
  $('#tierLegend').innerHTML = Object.entries(d.tiers).map(([t, n]) =>
    `<span><i style="background:${colors[t]}"></i>${t} ${Math.round(n / total * 100)}%</span>`).join('');
  const max = Math.max(1, ...d.top_merchants.map(m => m.redemptions));
  $('#topMerchants').innerHTML = d.top_merchants.map(m => `<div class="bar"><span>${esc(m.name)}</span>
    <div class="track"><div class="fill" style="width:${m.redemptions / max * 100}%"></div></div><span>${m.redemptions}</span></div>`).join('');
  $('#signals').innerHTML = d.demand_signals.length
    ? d.demand_signals.map(s => `<span class="chip">${esc(s.tag)} · ${s.count}</span>`).join('')
    : '<span class="hint">No signals yet. Chat with the Copilot to create some.</span>';
  const tick = [`${d.customers} members`, `${d.offers} live offers`, `${pkr(d.saved_pkr_90d)} saved in 90 days`,
    `${d.bills_scanned} bills scanned`, `${d.points_awarded.toLocaleString()} points awarded`, 'Model decides · code does the maths'];
  $('#ticker').innerHTML = [...tick, ...tick].map(t => `<span>${esc(t)} ✱</span>`).join('');
}

/* ---------------- rewards ---------------- */
async function loadRewards() {
  const rows = await api('/api/rewards');
  $('#rewardsBody').innerHTML = rows.length ? rows.map(r => `<tr><td>${esc(r.at.replace('T', ' '))}</td><td>${esc(r.customer)}</td>
    <td>${esc(r.merchant)}</td><td class="id">${esc(r.bill_number)}</td><td class="num">${Math.round(r.total).toLocaleString()}</td>
    <td class="num" style="color:var(--red)">+${r.points}</td></tr>`).join('')
    : '<tr><td colspan="6" class="empty">No bills yet. Scan one on the Copilot page.</td></tr>';
}
$('#resetDemo').addEventListener('click', () => ask('Reset all demo data?',
  'This restores the original customers, merchants and offers, and clears all points, scanned bills and chats.', 'Reset',
  async () => { await api('/api/reset', { method: 'POST' }); META = null; await loadMeta(); await loadCustomers(); greet(); loadRewards(); toast('Demo data reset'); }));

/* ---------------- admin tables ---------------- */
const TABLES = {
  customers: {
    title: 'Customers', kicker: 'Members', sub: 'Bogo Liv members the Copilot serves. Points include rewards from scanned bills.', add: 'Add customer',
    cols: [['id', 'ID'], ['name', 'Name'], ['tier', 'Tier'], ['city', 'Location'], ['interests', 'Interests'], ['points', 'Points']],
    cell: (k, r) => k === 'tier' ? `<span class="tier ${esc(r.tier)}">${esc(r.tier)}</span>`
      : k === 'city' ? `${esc(r.area)}, ${esc(r.city)}`
      : k === 'interests' ? (r.interests || []).map(t => `<span class="chip">${esc(t)}</span>`).join(' ')
      : k === 'points' ? Number(r.points).toLocaleString() : esc(r[k]),
    num: ['points'],
    fields: () => [
      { k: 'name', label: 'Full name', wide: true },
      { k: 'tier', label: 'Tier', options: META.tiers },
      { k: 'city', label: 'City', options: META.cities },
      { k: 'area', label: 'Area', hint: 'e.g. DHA, Gulberg' },
      { k: 'points', label: 'Points', type: 'number', def: 0 },
      { k: 'interests', label: 'Interests', wide: true, hint: 'Comma separated, e.g. sushi, coffee, gym', join: true },
    ],
  },
  merchants: {
    title: 'Merchants', kicker: 'Partners', sub: 'Partner businesses. A bill only earns points if its merchant is listed here.', add: 'Add merchant',
    cols: [['id', 'ID'], ['name', 'Name'], ['category', 'Category'], ['city', 'Location'], ['min_bill', 'Min bill (PKR)']],
    cell: (k, r) => k === 'city' ? `${esc(r.area)}, ${esc(r.city)}` : k === 'min_bill' ? Number(r.min_bill).toLocaleString() : esc(r[k]),
    num: ['min_bill'],
    fields: () => [
      { k: 'name', label: 'Business name', wide: true },
      { k: 'category', label: 'Category', options: META.categories },
      { k: 'min_bill', label: 'Minimum bill (PKR)', type: 'number', def: 1000 },
      { k: 'city', label: 'City', options: META.cities },
      { k: 'area', label: 'Area' },
    ],
  },
  offers: {
    title: 'Offers', kicker: 'Deals', sub: 'What members can redeem. Tier and day rules are enforced in code, not by the AI.', add: 'Add offer',
    cols: [['id', 'ID'], ['title', 'Offer'], ['merchant', 'Merchant'], ['type', 'Type'], ['tier', 'Tier'], ['days', 'Days'], ['typical_bill', 'Typical bill']],
    cell: (k, r) => k === 'tier' ? `<span class="tier ${esc(r.tier)}">${esc(r.tier)}</span>`
      : k === 'type' ? esc(r.type === 'percent_off' ? `${r.value}% off` : r.type === 'bogo' ? 'BOGO' : 'Free item')
      : k === 'days' ? esc(r.days.length === 7 ? 'Every day' : r.days.join(' '))
      : k === 'typical_bill' ? Number(r.typical_bill).toLocaleString() : esc(r[k]),
    num: ['typical_bill'],
    fields: () => [
      { k: 'title', label: 'Offer title', wide: true },
      { k: 'merchant_id', label: 'Merchant', options: META.merchants.map(m => [m.id, m.name]), wide: true },
      { k: 'type', label: 'Type', options: META.offer_types },
      { k: 'value', label: 'Discount %', type: 'number', def: 0, hint: 'Only for percent_off. Max 50.' },
      { k: 'tier', label: 'Minimum tier', options: META.tiers },
      { k: 'typical_bill', label: 'Typical bill (PKR)', type: 'number', def: 2000 },
      { k: 'days', label: 'Valid days', days: true, wide: true },
    ],
  },
};
let current = null, rows = [];

async function loadMeta() { META = META || await api('/api/meta'); return META; }

async function loadTable(name) {
  current = name;
  const t = TABLES[name];
  $('#h-table').textContent = t.title; $('#tKicker').textContent = t.kicker; $('#tSub').textContent = t.sub; $('#addLabel').textContent = t.add;
  $('#filter').value = '';
  $('#thead').innerHTML = `<tr>${t.cols.map(([, l]) => `<th>${l}</th>`).join('')}<th><span class="sr">Actions</span></th></tr>`;
  $('#tbody').innerHTML = '<tr><td class="empty" colspan="9">Loading…</td></tr>';
  await loadMeta();
  rows = await api('/api/admin/' + name);
  drawRows();
}
function drawRows() {
  const t = TABLES[current], f = $('#filter').value.trim().toLowerCase();
  const shown = rows.filter(r => !f || JSON.stringify(r).toLowerCase().includes(f));
  $('#count').textContent = `${shown.length} of ${rows.length}`;
  $('#tbody').innerHTML = shown.length ? shown.map(r => `<tr>${t.cols.map(([k]) =>
    `<td class="${k === 'id' ? 'id' : t.num.includes(k) ? 'num' : ''}">${t.cell(k, r)}</td>`).join('')}
    <td class="actions"><button class="icon-btn" data-edit="${esc(r.id)}" aria-label="Edit ${esc(r.name || r.title)}">${icon('edit')}</button>
    <button class="icon-btn danger" data-del="${esc(r.id)}" aria-label="Delete ${esc(r.name || r.title)}">${icon('trash')}</button></td></tr>`).join('')
    : `<tr><td class="empty" colspan="9">Nothing matches “${esc(f)}”.</td></tr>`;
}
$('#filter').addEventListener('input', drawRows);
$('#tbody').addEventListener('click', e => {
  const ed = e.target.closest('[data-edit]'), del = e.target.closest('[data-del]');
  if (ed) openForm(rows.find(r => r.id === ed.dataset.edit));
  if (del) {
    const r = rows.find(x => x.id === del.dataset.del);
    ask(`Delete ${r.name || r.title}?`, 'This cannot be undone (use Reset demo data on the Rewards page to restore the originals).', 'Delete', async () => {
      await api(`/api/admin/${current}/${r.id}`, { method: 'DELETE' });
      toast('Deleted'); META = null; await afterChange();
    });
  }
});
$('#addRow').addEventListener('click', () => openForm(null));

async function afterChange() {
  await loadTable(current);
  if (current !== 'offers') { META = null; await loadMeta(); }
  if (current === 'customers') await loadCustomers();
}

/* ---------------- dialogs ---------------- */
const dlg = $('#dlg');
$$('[data-close]', dlg).forEach(b => b.addEventListener('click', () => dlg.close()));
let editing = null;

function openForm(row) {
  editing = row;
  const t = TABLES[current];
  $('#dlgTitle').textContent = row ? `Edit ${row.name || row.title}` : t.add;
  $('#dlgErr').textContent = '';
  $('#dlgBody').innerHTML = t.fields().map(f => {
    const id = 'f-' + f.k;
    let v = row ? row[f.k] : f.def ?? '';
    if (f.join && Array.isArray(v)) v = v.join(', ');
    let control;
    if (f.days) {
      const on = row ? row.days : META.days;
      control = `<div class="days" role="group" aria-label="Valid days">${META.days.map(d =>
        `<label><input type="checkbox" name="days" value="${d}" ${on.includes(d) ? 'checked' : ''}><span>${d}</span></label>`).join('')}</div>`;
    } else if (f.options) {
      control = `<select class="input" id="${id}" name="${f.k}">${f.options.map(o => {
        const [val, lab] = Array.isArray(o) ? o : [o, o];
        return `<option value="${esc(val)}" ${String(v) === String(val) ? 'selected' : ''}>${esc(lab)}</option>`; }).join('')}</select>`;
    } else {
      control = `<input class="input" id="${id}" name="${f.k}" type="${f.type || 'text'}" value="${esc(v)}" ${f.type === 'number' ? 'min="0" inputmode="numeric"' : ''}>`;
    }
    return `<div class="field ${f.wide ? 'wide' : ''}"><label for="${id}">${f.label}</label>${control}${f.hint ? `<span class="hint">${f.hint}</span>` : ''}</div>`;
  }).join('');
  dlg.showModal();
  $('#dlgBody .input')?.focus();
}

$('#dlgForm').addEventListener('submit', async e => {
  e.preventDefault();
  const fd = new FormData(e.target), body = {};
  for (const f of TABLES[current].fields()) {
    if (f.days) body.days = fd.getAll('days');
    else body[f.k] = f.type === 'number' ? Number(fd.get(f.k)) : String(fd.get(f.k) ?? '');
  }
  $$('#dlgBody .input').forEach(i => i.removeAttribute('aria-invalid'));
  $('#dlgSave').disabled = true;
  try {
    if (editing) await send(`/api/admin/${current}/${editing.id}`, 'PUT', body);
    else await send(`/api/admin/${current}`, 'POST', body);
    dlg.close(); toast(editing ? 'Saved' : 'Added'); await afterChange();
  } catch (err) {
    $('#dlgErr').textContent = err.message;
    const field = TABLES[current].fields().find(f => err.message.toLowerCase().startsWith(f.k.replace('_', ' ')) || err.message.toLowerCase().includes(f.label.toLowerCase()));
    if (field) $('#f-' + field.k)?.setAttribute('aria-invalid', 'true');
  } finally { $('#dlgSave').disabled = false; }
});

const cdlg = $('#confirm');
function ask(title, text, yes, fn) {
  $('#cTitle').textContent = title; $('#cText').textContent = text; $('#cYes').textContent = yes; $('#cErr').textContent = '';
  $('#cYes').onclick = async () => {
    $('#cYes').disabled = true;
    try { await fn(); cdlg.close(); } catch (err) { $('#cErr').textContent = err.message; }
    finally { $('#cYes').disabled = false; }
  };
  cdlg.showModal(); $('#cNo').focus();
}
$('#cNo').addEventListener('click', () => cdlg.close());

/* ---------------- boot ---------------- */
(async () => {
  try {
    const h = await api('/api/health');
    $('#modelName').textContent = h.key_set ? (h.using || h.model) : 'No API key set';
    await loadMeta();
    await loadCustomers();
    greet();
  } catch (err) { toast(err.message, true); }
  route();
})();

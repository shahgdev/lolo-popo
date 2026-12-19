/* Lolo Popo front end: hash router, chat, admin tables, dashboard. No framework. */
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
  if (name === 'dashboard') loadDashboard().catch(e => toast(e.message, true));
  if (name === 'studio') loadStudio().catch(e => toast(e.message, true));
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
  bubble('bot', `Salaam ${c.name.split(' ')[0]}! I'm Lolo Popo, your Bogo Liv copilot.\nAsk me for deals, or attach a bill photo to earn points.`);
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

/* ---------------- charts (hand-written SVG, one series, red) ---------------- */
function tipFor(el) {
  let t = $('.tip', el);
  if (!t) { t = document.createElement('div'); t.className = 'tip'; el.appendChild(t); }
  return t;
}
const shortDate = iso => new Date(iso + 'T00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });

function lineChart(el, pts, { label = 'visits', fmt = v => v.toLocaleString() } = {}) {
  const W = 640, H = 220, L = 36, R = 12, T = 14, B = 26;
  const max = Math.max(1, ...pts.map(p => p.y));
  const nice = Math.ceil(max / 4) * 4 || 4;
  const x = i => L + (W - L - R) * (pts.length === 1 ? .5 : i / (pts.length - 1));
  const y = v => T + (H - T - B) * (1 - v / nice);
  const path = pts.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.y).toFixed(1)}`).join('');
  const area = `${path}L${x(pts.length - 1)},${y(0)}L${x(0)},${y(0)}Z`;
  const ticks = [0, nice / 2, nice];
  const peak = pts.reduce((a, p, i) => p.y > pts[a].y ? i : a, 0);
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)} per week, peak ${pts[peak].y}">
    <defs><linearGradient id="redFade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ff2d2d" stop-opacity=".28"/><stop offset="1" stop-color="#ff2d2d" stop-opacity="0"/></linearGradient></defs>
    <g class="grid">${ticks.map(t => `<line x1="${L}" x2="${W - R}" y1="${y(t)}" y2="${y(t)}"/>`).join('')}</g>
    <g class="axis">${ticks.map(t => `<text x="${L - 8}" y="${y(t) + 4}" text-anchor="end">${fmt(t)}</text>`).join('')}
      ${pts.map((p, i) => i % 3 === 0 || i === pts.length - 1 ? `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${esc(p.x)}</text>` : '').join('')}</g>
    <path class="areafill" d="${area}"/><path class="line" d="${path}"/>
    <circle class="dotm" cx="${x(peak)}" cy="${y(pts[peak].y)}" r="5"/>
    <text class="val" x="${x(peak)}" y="${y(pts[peak].y) - 12}" text-anchor="middle">${fmt(pts[peak].y)}</text>
    <line class="cross" id="cx" y1="${T}" y2="${H - B}" style="display:none"/>
    <circle class="dotm" id="cd" r="5" style="display:none"/>
    ${pts.map((p, i) => `<rect class="hit" data-i="${i}" x="${x(i) - (W - L - R) / pts.length / 2}" y="${T}" width="${(W - L - R) / pts.length}" height="${H - T - B}"/>`).join('')}
  </svg>`;
  const tip = tipFor(el), svg = $('svg', el);
  svg.addEventListener('mousemove', e => {
    const r = e.target.closest('.hit'); if (!r) return;
    const i = +r.dataset.i, scale = svg.getBoundingClientRect().width / W;
    $('#cx', svg).setAttribute('x1', x(i)); $('#cx', svg).setAttribute('x2', x(i)); $('#cx', svg).style.display = '';
    $('#cd', svg).setAttribute('cx', x(i)); $('#cd', svg).setAttribute('cy', y(pts[i].y)); $('#cd', svg).style.display = '';
    tip.textContent = `Week of ${pts[i].x}: ${fmt(pts[i].y)} ${label}`;
    tip.style.left = x(i) * scale + 'px'; tip.style.top = y(pts[i].y) * scale + 'px'; tip.classList.add('on');
  });
  svg.addEventListener('mouseleave', () => { tip.classList.remove('on'); $('#cx', svg).style.display = 'none'; $('#cd', svg).style.display = 'none'; });
}

function columnChart(el, items) {
  const W = 320, H = 200, T = 22, B = 24, gap = 10;
  const max = Math.max(1, ...items.map(d => d.v));
  const bw = (W - gap * (items.length - 1)) / items.length;
  const top = items.reduce((a, d, i) => d.v > items[a].v ? i : a, 0);
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Visits by weekday, busiest ${esc(items[top].k)}">
    ${items.map((d, i) => { const h = (H - T - B) * d.v / max, x = i * (bw + gap), yy = H - B - h;
      return `<g><title>${esc(d.k)}: ${d.v} visits</title>
        <path class="col ${i === top ? '' : 'dim'}" d="M${x},${H - B}V${yy + 4}q0,-4 4,-4h${bw - 8}q4,0 4,4V${H - B}Z"/>
        ${i === top ? `<text class="val" x="${x + bw / 2}" y="${yy - 6}" text-anchor="middle">${d.v}</text>` : ''}
        <g class="axis"><text x="${x + bw / 2}" y="${H - 6}" text-anchor="middle">${esc(d.k)}</text></g></g>`; }).join('')}
  </svg>`;
}

function bars(el, items, { fmt = v => v.toLocaleString(), cls } = {}) {
  const max = Math.max(1, ...items.map(d => d.v));
  el.innerHTML = items.length ? items.map(d => `<div class="bar" title="${esc(d.k)}: ${fmt(d.v)}"><span>${esc(d.k)}</span>
    <div class="track"><div class="fill ${cls ? cls(d) : ''}" style="width:${d.v / max * 100}%"></div></div><span>${fmt(d.v)}</span></div>`).join('')
    : '<span class="hint">No data yet.</span>';
}

/* ---------------- dashboard ---------------- */
async function loadDashboard() {
  const d = await api('/api/overview');
  $('#kpis').innerHTML = [
    ['Members', d.customers, true], ['Merchants', d.merchants], ['Live offers', d.offers],
    ['Bills scanned', d.bills_scanned], ['Points awarded', d.points_awarded.toLocaleString()],
    ['Campaigns live', `${d.campaigns.approved}/${d.campaigns.total}`],
    ['Campaign reach', d.campaigns.reach], ['Saved · 90 days', pkr(d.saved_pkr_90d)],
  ].map(([k, v, hot]) => `<div class="kpi ${hot ? 'hot' : 'neu'}"><small>${k}</small><big>${esc(v)}</big></div>`).join('');
  lineChart($('#netWeekly'), d.weekly.map(w => ({ x: shortDate(w.week), y: w.visits })), { label: 'redemptions' });
  bars($('#netCategory'), d.by_category.map(c => ({ k: c.label, v: c.value })));
  bars($('#netCity'), d.by_city.map(c => ({ k: c.label, v: c.value })));
  bars($('#tierBars'), Object.entries(d.tiers).map(([k, v]) => ({ k, v })), { cls: x => 'tier-' + x.k });
  bars($('#topMerchants'), d.top_merchants.map(m => ({ k: m.name, v: m.redemptions })));
  $('#signals').innerHTML = d.demand_signals.length
    ? d.demand_signals.map(s => `<span class="chip">${esc(s.tag)} · ${s.count}</span>`).join('')
    : '<span class="hint">No signals yet. Chat with the Copilot to create some.</span>';
}

/* ---------------- growth studio (Theme 02) ---------------- */
let studio = { mid: null, data: null, session: '' };
const opt = (v, l, sel) => `<option value="${esc(v)}" ${sel ? 'selected' : ''}>${esc(l)}</option>`;
function merchantInfo(mid) { return META.merchants.find(m => m.id === mid); }

async function loadStudio() {
  await loadMeta();
  const sel = $('#mSel');
  if (!sel.options.length || sel.options.length !== META.merchants.length) {
    sel.innerHTML = META.merchants.map(m => opt(m.id, `${m.name} · ${m.city}`)).join('');
    if (studio.mid && META.merchants.some(m => m.id === studio.mid)) sel.value = studio.mid;
  }
  if (studio.mid !== sel.value) { studio.mid = sel.value; studio.session = ''; $('#mLog').innerHTML = ''; mGreet(); }
  const m = merchantInfo(studio.mid);
  const areas = META.areas[m.city] || [];
  $('#aInterest').innerHTML = opt('', `Fits ${m.category} (default)`) + META.interests.map(i => opt(i, i)).join('');
  $('#aArea').innerHTML = opt('', `All of ${m.city}`) + areas.map(a => opt(a, a)).join('');
  $('#aTier').innerHTML = opt('', 'Any tier') + META.tiers.map(t => opt(t, t)).join('');
  const d = studio.data = await api(`/api/merchants/${studio.mid}/insights`);
  const s = d.stats, c = d.compare;
  $('#sKpis').innerHTML = [
    ['Visits · 90 days', s.visits_90d, true], ['Unique customers', s.unique_customers],
    ['Revenue', pkr(s.revenue_pkr)], ['Average bill', pkr(s.avg_bill_pkr)],
  ].map(([k, v, hot]) => `<div class="kpi ${hot ? 'hot' : 'neu'}"><small>${k}</small><big>${esc(v)}</big></div>`).join('');
  lineChart($('#sWeekly'), s.weekly.map(w => ({ x: shortDate(w.week), y: w.visits })));
  columnChart($('#sWeekday'), s.by_weekday.map(w => ({ k: w.day, v: w.visits })));
  const segName = { new: 'New', regular: 'Regulars', lapsed: 'Lapsed', big_spenders: 'Big spenders' };
  $('#sSegs').innerHTML = Object.entries(d.segments.segments).map(([k, v]) =>
    `<div class="seg"><big>${v}</big><b>${segName[k]}</b><small>${esc(d.segments.definitions[k])}</small></div>`).join('');
  bars($('#sTiers'), s.by_tier.map(t => ({ k: t.tier, v: t.visits })), { cls: x => 'tier-' + x.k });
  $('#sCompare').innerHTML = `<div class="cmp"><div><small>Your visits</small><b>${c.your_visits}</b><small>area avg ${c.peer_avg_visits}</small></div>
    <div><small>Your avg bill</small><b>${pkr(c.your_avg_bill)}</b><small>area avg ${pkr(c.peer_avg_bill)}</small></div></div>
    <div class="rank">Rank <em>#${c.rank_by_visits}</em> of ${c.of} ${esc(s.category)}s in ${esc(s.city)}</div>`;
  bars($('#sOffers'), s.top_offers.map(o => ({ k: o.title, v: o.redemptions })));
  paintAudience(d.audience);
  $('#sPartners').innerHTML = d.partners.length ? d.partners.map(p => `<div class="neu partner">
      <span class="kicker">${esc(p.category)} · ${esc(p.area)}</span><div class="pname">${esc(p.name)}</div>
      <div class="nums"><div><b>${p.shared_customers}</b><small>shared</small></div><div><b>${p.their_customers_new_to_you}</b><small>new to you</small></div></div>
      <p>${esc(p.idea)}</p>
      <button class="btn ghost" type="button" data-partner="${esc(p.merchant_id)}"><svg class="i"><use href="#i-link"/></svg>Joint campaign</button></div>`).join('')
    : '<p class="hint">No other-category merchants in this city yet.</p>';
  paintCampaigns(d.campaigns);
}
$('#mSel').addEventListener('change', () => loadStudio().catch(e => toast(e.message, true)));

function paintAudience(a) {
  $('#aSize').textContent = a.size;
  bars($('#aAreas'), a.by_area.map(x => ({ k: x.area, v: x.count })));
}
async function refreshAudience() {
  const q = new URLSearchParams({ interest: $('#aInterest').value, area: $('#aArea').value, tier: $('#aTier').value });
  paintAudience(await api(`/api/merchants/${studio.mid}/audience?${q}`));
}
['#aInterest', '#aArea', '#aTier'].forEach(id => $(id).addEventListener('change', () => refreshAudience().catch(e => toast(e.message, true))));

function paintCampaigns(list) {
  $('#sCamps').innerHTML = list.length ? list.map(c => `<div class="camp">
    <div class="ct"><b>${esc(c.title)}</b><span class="pstatus ${esc(c.status)}">${esc(c.status)}</span></div>
    <div class="meta">${esc(c.channel)} · ${c.discount_pct}% off · reaches ${c.audience_size}${c.partner ? ' · with ' + esc(c.partner) : ''}</div>
    <div class="msg-preview">${esc(c.message_en)}</div>${c.message_ur ? `<div class="meta">${esc(c.message_ur)}</div>` : ''}
    <div class="acts">${c.status !== 'approved' ? `<button class="btn" type="button" data-approve="${esc(c.id)}"><svg class="i"><use href="#i-check"/></svg>Approve</button>`
      : `<button class="btn ghost" type="button" data-pause="${esc(c.id)}">Pause</button>`}
      <button class="icon-btn danger" type="button" data-cdel="${esc(c.id)}" aria-label="Delete ${esc(c.title)}">${icon('trash')}</button></div></div>`).join('')
    : '<div class="muted-empty">No campaigns yet. Ask the growth agent, or press New.</div>';
}
async function refreshCampaigns() { paintCampaigns(await api(`/api/campaigns?merchant_id=${studio.mid}`)); }
$('#sCamps').addEventListener('click', async e => {
  const a = e.target.closest('[data-approve]'), p = e.target.closest('[data-pause]'), d = e.target.closest('[data-cdel]');
  try {
    if (a) { await api(`/api/campaigns/${a.dataset.approve}/approve`, { method: 'POST' }); toast('Campaign approved'); }
    if (p) { await api(`/api/campaigns/${p.dataset.pause}/pause`, { method: 'POST' }); toast('Campaign paused'); }
    if (d) return ask('Delete this campaign?', 'The draft or live campaign will be removed.', 'Delete',
      async () => { await api(`/api/campaigns/${d.dataset.cdel}`, { method: 'DELETE' }); toast('Deleted'); await refreshCampaigns(); });
    if (a || p) await refreshCampaigns();
  } catch (err) { toast(err.message, true); }
});

const cmpDlg = $('#cmpDlg');
$$('[data-close]', cmpDlg).forEach(b => b.addEventListener('click', () => cmpDlg.close()));
function openCampaign(pre = {}) {
  const m = merchantInfo(studio.mid);
  $('#cmpTitle').textContent = pre.partner_id ? 'Joint campaign' : 'New campaign';
  $('#c-title').value = pre.title || '';
  $('#c-interest').innerHTML = opt('', `Fits ${m.category}`) + META.interests.map(i => opt(i, i, i === pre.interest)).join('');
  $('#c-area').innerHTML = opt('', `All of ${m.city}`) + (META.areas[m.city] || []).map(a => opt(a, a, a === pre.area)).join('');
  $('#c-tier').innerHTML = opt('', 'Any tier') + META.tiers.map(t => opt(t, t, t === pre.tier)).join('');
  $('#c-partner').innerHTML = opt('', 'None') + META.merchants.filter(x => x.id !== m.id && x.city === m.city && x.category !== m.category)
    .map(x => opt(x.id, `${x.name} (${x.category})`, x.id === pre.partner_id)).join('');
  $('#c-en').value = pre.message_en || ''; $('#c-ur').value = pre.message_ur || ''; $('#c-discount').value = 20;
  $('#cmpErr').textContent = '';
  cmpDlg.showModal(); $('#c-title').focus();
}
$('#newCamp').addEventListener('click', () => openCampaign());
$('#aDraft').addEventListener('click', () => {
  const m = merchantInfo(studio.mid), i = $('#aInterest').value;
  openCampaign({ interest: i, area: $('#aArea').value, tier: $('#aTier').value,
    title: `${i ? i[0].toUpperCase() + i.slice(1) : 'New faces'} at ${m.name}`,
    message_en: `First time at ${m.name}? Show your Bogo Liv card for 20% off this week.`,
    message_ur: `${m.name} pehli dafa? Is hafte Bogo Liv card dikha kar 20% off payein.` });
});
$('#sPartners').addEventListener('click', e => {
  const b = e.target.closest('[data-partner]'); if (!b) return;
  const m = merchantInfo(studio.mid), p = merchantInfo(b.dataset.partner);
  openCampaign({ partner_id: p.id, title: `${m.name} × ${p.name}`,
    message_en: `Spend at ${m.name}, unlock 20% at ${p.name} this week (and the other way round).`,
    message_ur: `${m.name} par kharch karein aur is hafte ${p.name} par 20% off payein.` });
});
$('#cmpForm').addEventListener('submit', async e => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target));
  body.merchant_id = studio.mid; body.discount_pct = Number(body.discount_pct);
  $('#cmpSave').disabled = true;
  try { await send('/api/campaigns', 'POST', body); cmpDlg.close(); toast('Draft saved. Approve it to go live.'); await refreshCampaigns(); }
  catch (err) { $('#cmpErr').textContent = err.message; }
  finally { $('#cmpSave').disabled = false; }
});

/* merchant growth agent chat */
const mLog = $('#mLog');
function mBubble(cls, text) { const d = document.createElement('div'); d.className = 'msg ' + cls; d.textContent = text; mLog.appendChild(d); mLog.scrollTop = mLog.scrollHeight; return d; }
function mGreet() { const m = merchantInfo(studio.mid); mBubble('bot', `Hi ${m.name}! I'm your growth agent. I can read your numbers, find new customers, and draft campaigns for you to approve.`); }
$$('#mPrompts button').forEach(b => b.addEventListener('click', () => { $('#mq').value = b.textContent; $('#mComposer').requestSubmit(); }));
$('#mComposer').addEventListener('submit', async e => {
  e.preventDefault();
  const q = $('#mq').value.trim(); if (!q) return;
  mBubble('me', q); $('#mq').value = ''; $('#mSend').disabled = true;
  const wait = document.createElement('div'); wait.className = 'msg bot';
  wait.innerHTML = '<span class="typing" aria-label="Thinking"><i></i><i></i><i></i></span>'; mLog.appendChild(wait);
  try {
    const r = await send('/api/merchant-chat', 'POST', { merchant_id: studio.mid, message: q, session_id: studio.session });
    wait.remove(); studio.session = r.session_id; mBubble('bot', r.reply);
    if (r.trace.length) {
      const s = document.createElement('div'); s.className = 'steps';
      s.innerHTML = `<span>Agent steps:</span>${r.trace.map(t => `<code>${esc(t.tool)}</code>`).join('<span>→</span>')}`;
      mLog.appendChild(s); mLog.scrollTop = mLog.scrollHeight;
    }
    if (r.trace.some(t => t.tool === 'draft_campaign')) { await refreshCampaigns(); toast('The agent saved a draft. Review and approve it.'); }
  } catch (err) { wait.remove(); mBubble('err', err.message); }
  finally { $('#mSend').disabled = false; }
});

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

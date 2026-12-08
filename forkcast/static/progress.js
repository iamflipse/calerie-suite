/* Progress: streak, weight log + chart, calories over time, macro averages, BMI. */
'use strict';
const PG = { data: null, wr: '90', cr: '7' };

async function renderProgress(el) {
  el.innerHTML = `<header class="top"><h2 class="title">Progress</h2></header><p class="muted" style="padding:30px;text-align:center">Loading…</p>`;
  PG.data = await GET('/api/progress?today=' + today());
  S.profile = PG.data.profile;
  if (S.tab === 'progress') drawProgress(el);
}

function drawProgress(el) {
  const { weights, days, streak } = PG.data, p = S.profile, t = p.targets, td = today(), u = wUnit(), photos = PG.data.photos || [];
  const stepDays = Object.fromEntries((PG.data.steps || []).map(x => [x.day, x.steps]));
  const cur = weights.length ? weights[weights.length - 1].kg : p.weight_kg;
  const start = weights.length ? weights[0].kg : p.weight_kg;
  const goal = p.goal === 'maintain' ? null : p.target_weight_kg;
  const done = goal == null ? 0 : clamp((start - cur) / ((start - goal) || 1), 0, 1);
  const byDay = Object.fromEntries(days.map(d => [d.day, d]));
  const wkDots = [...Array(7)].map((_, i) => addDays(weekStart(td), i));

  // calories window
  const n = Number(PG.cr), cdays = [...Array(n)].map((_, i) => addDays(td, i - n + 1));
  const logged = cdays.map(d => byDay[d]).filter(Boolean);
  const avg = k => logged.length ? logged.reduce((s, d) => s + d[k], 0) / logged.length : 0;
  const av = k => k === 'carbs' ? (logged.length ? logged.reduce((s, d) => s + carbsOf(d), 0) / logged.length : 0) : avg(k);   // net carbs on keto
  const bmi = cur / Math.pow(p.height_cm / 100, 2);
  const bmiLab = bmi < 18.5 ? 'Underweight' : bmi < 25 ? 'Healthy' : bmi < 30 ? 'Overweight' : 'Obese';

  el.innerHTML = `<header class="top"><h2 class="title">Progress</h2></header>
    <div class="stats3">
      <div class="card stat fire"><b>${icon('flame')}${streak.current}</b><small>day streak</small></div>
      <div class="card stat"><b>${streak.best}</b><small>best streak</small></div>
      <div class="card stat"><b>${streak.logged_days}</b><small>days logged</small></div></div>
    <div class="card" style="margin-top:10px;padding:14px 10px"><div class="week" style="margin:0">${wkDots.map(d => {
      const on = !!byDay[d];
      return `<div class="wd ${d > td ? 'future' : ''}">${'SMTWTFS'[dparse(d).getDay()]}<div class="ring" style="display:grid;place-items:center;border-radius:50%;${on ? 'background:var(--accent);color:#fff' : 'border:2px dashed var(--line)'}">${on ? icon('check') : ''}</div></div>`;
    }).join('')}</div></div>

    <div class="section"><h3>Weight</h3><button class="btn sm" data-act="logWeight">${icon('plus')}Log weight</button></div>
    <div class="card">
      <div class="chead"><div><div class="l">Current</div><div class="v">${wShow(cur)} <small>${u}</small></div></div>
        ${goal != null ? `<div style="text-align:right"><div class="l">Goal</div><div class="v">${wShow(goal)} <small>${u}</small></div></div>` : ''}</div>
      ${weightChart(weights, goal)}
      <div class="rng">${[['30', '30 days'], ['90', '90 days'], ['365', '1 year'], ['all', 'All']].map(([v, l]) => `<button class="${PG.wr === v ? 'on' : ''}" data-act="pgW" data-v="${v}">${l}</button>`).join('')}</div>
      ${goal != null ? `<div class="goalbar"><div class="bar"><i style="width:${done * 100}%;background:var(--good)"></i></div>
        <div class="ends"><span>Start ${wShow(start)}</span><span>${Math.round(done * 100)}% there · ${wShow(Math.abs(cur - goal))} ${u} to go</span></div></div>` : ''}
    </div>

    <div class="section"><h3>Progress photos</h3>${photos.length >= 2 ? `<button class="btn sm soft" data-act="bodyCompare">${icon('columns')}Compare</button>` : ''}</div>
    <div class="bgrid">
      <button class="bph add" data-act="bodyAdd"><span style="position:static;background:none;color:inherit;padding:0;text-align:center;font-size:13px">${icon('plus')}Add photo</span></button>
      ${photos.slice(0, 11).map(p => `<button class="bph" data-act="bodyView" data-id="${p.id}"><img loading="lazy" src="/body/${p.photo.replace('.jpg', '_t.jpg')}" alt="">
        <span>${esc(shortDay(p.day))}${p.weight_kg ? '<br>' + wShow(p.weight_kg) + ' ' + u : ''}</span></button>`).join('')}
    </div>
    ${photos.length ? '' : '<p class="note">Take one in the same spot and light every week or two. Each photo is shown with your weight on that day.</p>'}

    <div class="section"><h3>Calories</h3></div>
    <div class="card">
      <div class="chead"><div><div class="l">Daily average</div><div class="v">${fmt(avg('kcal'))} <small>kcal</small></div></div>
        <div style="text-align:right"><div class="l">Goal</div><div class="v">${fmt(t.kcal)}</div></div></div>
      ${calChart(cdays, byDay, t.kcal)}
      <div class="rng">${[['7', '7 days'], ['30', '30 days'], ['90', '90 days']].map(([v, l]) => `<button class="${PG.cr === v ? 'on' : ''}" data-act="pgC" data-v="${v}">${l}</button>`).join('')}</div>
      <p class="note" style="padding:12px 2px 0">${logged.length ? `Average of the ${logged.length} day${logged.length > 1 ? 's' : ''} you logged in this window.` : 'No meals logged in this window yet.'}</p>
    </div>

    <div class="section"><h3>Macros and nutrients, daily average</h3><button class="btn sm soft" data-act="nutrientsWeek">${icon('heart')}Vitamins</button></div>
    <div class="card">${[...MACROS.map(m => [...m, 'g']), ...EXTRAS].map(([k, l, c, unit]) => `<div style="margin-bottom:14px"><div style="display:flex;justify-content:space-between;font-weight:700;margin-bottom:6px">
        <span><i class="dot" style="background:${c};margin-right:7px"></i>${macroLabel(k, l)}</span><span>${fmt(av(k))} ${kindOf(k) === 'track' ? `${unit} <span class="muted">· ${KIND[k] === 'goal' ? 'no goal' : 'no limit'}</span>` : `<span class="muted">/ ${fmt(t[k])} ${unit}</span>`}</span></div>
        ${kindOf(k) === 'track' ? '' : logged.length ? meter(av(k), t[k], c, nutState(k, av(k), t[k], null, unit)) : '<div class="bar"></div>'}</div>`).join('')}</div>

    <div class="section"><h3>Activity, last ${n} days</h3></div>
    <div class="stats3">
      <div class="card stat"><b>${fmt(cdays.reduce((s, d) => s + (stepDays[d] || 0), 0) / Math.max(1, cdays.filter(d => stepDays[d]).length))}</b><small>steps a day</small></div>
      <div class="card stat"><b>${cdays.filter(d => (PG.data.exercise || {})[d]).length}</b><small>workout days</small></div>
      <div class="card stat"><b>${fmt(cdays.reduce((s, d) => s + ((PG.data.exercise || {})[d] || 0), 0))}</b><small>kcal exercise</small></div></div>

    <div class="section"><h3>BMI</h3></div>
    <div class="card"><div class="chead" style="margin-bottom:0"><div><div class="v">${r1(bmi)}</div></div><span class="tag" style="height:30px;font-size:13px">${bmiLab}</span></div>
      <div class="bmi"><i style="left:${clamp((bmi - 15) / 22 * 100, 0, 100)}%"></i></div>
      <div class="legend"><span><i class="dot" style="background:#4C9BE8"></i>Under 18.5</span><span><i class="dot" style="background:#2FB573"></i>18.5–25</span><span><i class="dot" style="background:#E9A53B"></i>25–30</span><span><i class="dot" style="background:#E0554F"></i>30+</span></div></div>`;
}
ACT.pgW = b => { PG.wr = b.dataset.v; drawProgress($('#view')); };
ACT.pgC = b => { PG.cr = b.dataset.v; drawProgress($('#view')); };

function weightChart(weights, goalKg) {
  const td = today(), from = PG.wr === 'all' ? '0000' : addDays(td, -Number(PG.wr));
  const pts = weights.filter(w => w.day >= from);
  if (!pts.length) return `<div class="empty" style="padding:26px 10px;margin:4px 0"><b>No weigh-ins yet</b>Log your weight to start the chart.</div>`;
  const W = 340, H = 170, L = 34, R = 10, T = 12, B = 22, conv = kg => wUnit() === 'kg' ? kg : kg * LB;
  const vals = pts.map(p => conv(p.kg)), g = goalKg == null ? null : conv(goalKg);
  let lo = Math.min(...vals, g ?? Infinity), hi = Math.max(...vals, g ?? -Infinity);
  const padv = Math.max(1, (hi - lo) * 0.15); lo -= padv; hi += padv;
  const t0 = dparse(pts[0].day).getTime(), t1 = Math.max(dparse(pts[pts.length - 1].day).getTime(), t0 + 864e5 * 6);
  const x = d => L + (dparse(d).getTime() - t0) / (t1 - t0) * (W - L - R), y = v => T + (hi - v) / (hi - lo) * (H - T - B);
  const path = pts.map((p, i) => `${i ? 'L' : 'M'}${x(p.day).toFixed(1)},${y(conv(p.kg)).toFixed(1)}`).join(' ');
  const area = `${path} L${x(pts[pts.length - 1].day).toFixed(1)},${H - B} L${x(pts[0].day).toFixed(1)},${H - B} Z`;
  const ticks = [0, 1, 2, 3].map(i => lo + (hi - lo) * i / 3);
  const lab = d => dparse(d).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
  const last = pts[pts.length - 1];
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Weight over time">
    <defs><linearGradient id="wg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--accent)" stop-opacity=".28"/><stop offset="1" stop-color="var(--accent)" stop-opacity="0"/></linearGradient></defs>
    ${ticks.map(v => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)" stroke-width="1"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${Math.round(v)}</text>`).join('')}
    ${g != null ? `<line x1="${L}" x2="${W - R}" y1="${y(g)}" y2="${y(g)}" stroke="var(--good)" stroke-width="1.5" stroke-dasharray="5 5"/><text x="${W - R}" y="${y(g) - 5}" text-anchor="end" style="fill:var(--good)">goal</text>` : ''}
    ${pts.length > 1 ? `<path d="${area}" fill="url(#wg)"/><path d="${path}" fill="none" stroke="var(--accent)" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>` : ''}
    ${pts.length <= 40 ? pts.map(p => `<circle cx="${x(p.day)}" cy="${y(conv(p.kg))}" r="3" fill="var(--card)" stroke="var(--accent)" stroke-width="2"/>`).join('') : ''}
    <circle cx="${x(last.day)}" cy="${y(conv(last.kg))}" r="5" fill="var(--accent)" stroke="var(--card)" stroke-width="2"/>
    <text x="${L}" y="${H - 5}">${lab(pts[0].day)}</text><text x="${W - R}" y="${H - 5}" text-anchor="end">${lab(dstr(new Date(t1)))}</text></svg>`;
}

function calChart(cdays, byDay, target) {
  const W = 340, H = 170, L = 34, R = 8, T = 12, B = 22, n = cdays.length;
  const hi = Math.max(target * 1.25, ...cdays.map(d => byDay[d] ? byDay[d].kcal : 0)) || 2000;
  const y = v => T + (hi - v) / hi * (H - T - B), bw = (W - L - R) / n, gap = n > 40 ? 0.6 : n > 10 ? 1.5 : 6;
  const lab = d => n <= 7 ? 'SMTWTFS'[dparse(d).getDay()] : dparse(d).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
  const every = n <= 7 ? 1 : n <= 30 ? 7 : 21;
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Calories per day">
    ${[0, 0.5, 1].map(f => `<line x1="${L}" x2="${W - R}" y1="${y(hi * f)}" y2="${y(hi * f)}" stroke="var(--line)"/><text x="${L - 6}" y="${y(hi * f) + 4}" text-anchor="end">${hi * f >= 1000 ? (hi * f / 1000).toFixed(1) + 'k' : Math.round(hi * f)}</text>`).join('')}
    ${cdays.map((d, i) => {
      const v = byDay[d] ? byDay[d].kcal : 0, x = L + i * bw + gap / 2, w = Math.max(1, bw - gap), h = Math.max(0, H - B - y(v)), r = Math.min(5, w / 2);
      return (v ? `<rect x="${x.toFixed(1)}" y="${y(v).toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="${r}" fill="${v > target * 1.2 ? 'var(--danger)' : v > target * 1.05 ? 'var(--warn)' : 'var(--accent)'}"/>`
        : `<rect x="${x.toFixed(1)}" y="${H - B - 3}" width="${w.toFixed(1)}" height="3" rx="1.5" fill="var(--track)"/>`) +
        ((n - 1 - i) % every === 0 ? `<text x="${(x + w / 2).toFixed(1)}" y="${H - 5}" text-anchor="middle">${lab(d)}</text>` : '');
    }).join('')}
    <line x1="${L}" x2="${W - R}" y1="${y(target)}" y2="${y(target)}" stroke="var(--ink)" stroke-width="1.5" stroke-dasharray="5 5" opacity=".55"/>
    <text x="${W - R}" y="${y(target) - 5}" text-anchor="end" style="fill:var(--ink)">goal</text></svg>`;
}

ACT.logWeight = () => {
  const cur = PG.data && PG.data.weights.length ? PG.data.weights[PG.data.weights.length - 1].kg : S.profile.weight_kg;
  const recent = PG.data ? PG.data.weights.slice(-5).reverse() : [];
  const el = openSheet(`<h2>Log weight</h2>
    <div class="grid2"><label class="field"><span>Weight (${wUnit()})</span><input class="inp" id="lw" type="number" inputmode="decimal" step="0.1" value="${wShow(cur)}"></label>
      <label class="field"><span>Date</span><input class="inp" id="ld" type="date" value="${today()}" max="${today()}"></label></div>
    <button class="btn" id="lwgo">Save</button>
    ${recent.length ? `<div class="section" style="margin-top:18px"><h3 style="font-size:15px">Recent</h3></div><div class="card list">${recent.map(w =>
      `<div class="li"><span class="k">${esc(niceDay(w.day))}</span><span class="v">${wShow(w.kg)} ${wUnit()}</span><button class="iconbtn clear" data-wdel="${w.day}" aria-label="Delete">${icon('trash')}</button></div>`).join('')}</div>` : ''}`, { panel: true });
  setTimeout(() => { const i = $('#lw', el); i.focus(); i.select(); }, 300);
  $('#lwgo', el).onclick = async () => {
    const kg = wParse($('#lw', el).value);
    if (!(kg > 20 && kg < 400)) return toast('That weight looks off');
    await POST('/api/weight', { day: $('#ld', el).value || today(), kg });
    await closeSheet();
    toast('Weight logged');
    if (S.tab === 'progress') renderProgress($('#view')); else { S.profile = await GET('/api/profile'); render(); }
  };
  el.addEventListener('click', async e => {
    const b = e.target.closest('[data-wdel]'); if (!b) return;
    await DEL('/api/weight/' + b.dataset.wdel);
    await closeSheet(); toast('Removed');
    if (S.tab === 'progress') renderProgress($('#view'));
  });
};

/* ---------- progress photos ---------- */
const shortDay = d => dparse(d).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: dparse(d).getFullYear() === new Date().getFullYear() ? undefined : '2-digit' });
ACT.bodyAdd = () => {
  const el = openSheet(`<h2>Add a progress photo</h2>
    <div class="grid2"><label class="field"><span>Date</span><input class="inp" id="bd" type="date" value="${today()}" max="${today()}"></label>
      <label class="field"><span>Note (optional)</span><input class="inp" id="bn" maxlength="80" placeholder="Front, morning"></label></div>
    <button class="btn" id="bcam">${icon('camera')}Take a photo</button>
    <button class="btn ghost" id="bpick" style="margin-top:10px">${icon('image')}Choose from library</button>
    <input type="file" id="bf1" accept="image/*" capture="user" hidden><input type="file" id="bf2" accept="image/*" hidden>
    <p class="note" style="text-align:center">Photos stay on your own machine. They are shown next to your weight on that date.</p>`, { panel: true });
  $('#bcam', el).onclick = () => $('#bf1', el).click();
  $('#bpick', el).onclick = () => $('#bf2', el).click();
  $('#bf1', el).onchange = $('#bf2', el).onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    try {
      toast('Saving photo…');
      const image = await fileToDataUrl(f, 1600);
      await POST('/api/body-photos', { image, day: $('#bd', el).value || today(), note: $('#bn', el).value });
      await closeSheet(); toast('Photo added');
      if (S.tab === 'progress') renderProgress($('#view'));
    } catch (err) { toast(err.message || 'Could not save that photo'); }
  };
};
ACT.bodyView = b => {
  const p = PG.data.photos.find(x => x.id === Number(b.dataset.id)); if (!p) return;
  const el = openSheet(`${sheetHead(shortDay(p.day), `<button class="iconbtn" id="bdel" aria-label="Delete">${icon('trash')}</button>`)}
    <div class="body"><img src="/body/${p.photo}" alt="" style="width:100%;border-radius:22px;background:var(--track)">
      <div class="chead" style="margin:14px 4px 0"><div><div class="l">${esc(niceDay(p.day))}</div><div class="v">${p.weight_kg ? wShow(p.weight_kg) + ` <small>${wUnit()}</small>` : '<small>no weigh-in near this date</small>'}</div></div></div>
      ${p.note ? `<p class="muted" style="margin:6px 4px">${esc(p.note)}</p>` : ''}</div>
    ${PG.data.photos.length >= 2 ? `<div class="foot"><button class="btn" id="bcmp">${icon('columns')}Compare with another</button></div>` : ''}`);
  $('#bdel', el).onclick = async () => {
    if (!await confirmPanel('Delete this photo?', 'It is removed from this machine.', 'Delete')) return;
    await DEL('/api/body-photos/' + p.id); await closeSheet(); toast('Photo deleted'); renderProgress($('#view'));
  };
  const c = $('#bcmp', el);
  if (c) c.onclick = async () => { await closeSheet(); setTimeout(() => openCompare(p.id), 40); };
};
ACT.bodyCompare = () => openCompare();
function openCompare(withId) {
  const ph = [...PG.data.photos].sort((a, b) => a.day < b.day ? -1 : a.day > b.day ? 1 : a.id - b.id);   // oldest first
  let a = 0, b = ph.length - 1;
  if (withId != null) { const i = ph.findIndex(x => x.id === withId); if (i === 0) { a = 0; b = ph.length - 1; } else { a = 0; b = i; } }
  const el = openSheet(`${sheetHead('Compare')}<div class="body" id="cmpbody"></div>`);
  const draw = () => {
    const A = ph[a], B = ph[b], days = Math.round((dparse(B.day) - dparse(A.day)) / 864e5);
    const dw = A.weight_kg && B.weight_kg ? B.weight_kg - A.weight_kg : null;
    const side = (p, i, key) => `<div class="side"><img src="/body/${p.photo}" alt="">
      <div class="cap"><b>${p.weight_kg ? wShow(p.weight_kg) + ' ' + wUnit() : '–'}</b><small>${esc(shortDay(p.day))}</small></div>
      <div class="nav"><button data-s="${key}" data-d="-1" ${i <= 0 ? 'disabled' : ''} aria-label="Earlier">${icon('left')}</button>
        <button data-s="${key}" data-d="1" ${i >= ph.length - 1 ? 'disabled' : ''} aria-label="Later">${icon('right')}</button></div></div>`;
    $('#cmpbody', el).innerHTML = `
      <div class="card" style="text-align:center;margin-bottom:12px;padding:14px"><div class="v" style="font-size:26px;font-weight:800;letter-spacing:-.02em;color:${dw == null ? 'inherit' : dw < 0 ? 'var(--good)' : dw > 0 ? 'var(--accent)' : 'inherit'}">
        ${dw == null ? 'No weigh-ins to compare' : (dw > 0 ? '+' : dw < 0 ? '−' : '') + wShow(Math.abs(dw)) + ' ' + wUnit()}</div>
        <div class="muted small" style="font-weight:700">${Math.abs(days)} day${Math.abs(days) === 1 ? '' : 's'} apart</div></div>
      <div class="cmp">${side(A, a, 'a')}${side(B, b, 'b')}</div>`;
  };
  el.addEventListener('click', e => {
    const btn = e.target.closest('[data-s]'); if (!btn) return;
    if (btn.dataset.s === 'a') a = clamp(a + Number(btn.dataset.d), 0, ph.length - 1); else b = clamp(b + Number(btn.dataset.d), 0, ph.length - 1);
    draw();
  });
  draw();
}

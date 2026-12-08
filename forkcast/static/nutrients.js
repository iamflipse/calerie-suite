/* Vitamins and minerals: today's totals against targets, the 7-day gaps view with food suggestions,
   and supplements (which count towards the totals but are shown apart from food). */
'use strict';
const NU = { tab: 'day', day: null, data: null, week: null, all: null, showAll: false };
const mfmt = (v, unit) => v == null ? '–' : (unit === 'g' ? Math.round(v * 10) / 10 : v >= 100 ? Math.round(v) : Math.round(v * 10) / 10).toLocaleString('en-US');
/* State colours: on track or under a limit is green, low is amber, over a limit is amber and red only when far over (150%+). */
const STATUS_COLOR = { ok: 'var(--good)', low: 'var(--warn)', over: 'var(--warn)', far: 'var(--danger)', unknown: 'var(--faint)', tracked: 'var(--muted)' };
const microColor = n => STATUS_COLOR[n.status === 'over' && n.pct > 1.5 ? 'far' : n.status];
const NU_BAR = 'var(--water)';     // progress colour for every vitamin and mineral; the state is in the words

async function openNutrients(tab = 'day') {
  NU.tab = tab; NU.day = S.day; NU.showAll = false; NU.all = null; NU.week = null;
  const el = openSheet(`${sheetHead('Nutrients')}
    <div style="padding:0 16px 8px"><div class="seg" id="nutab">
      <button data-t="day">${esc(S.day === today() ? 'Today' : niceDay(S.day))}</button><button data-t="week">Last 7 days</button></div></div>
    <div class="body" id="nubody"><p class="muted" style="text-align:center;padding:30px">Loading…</p></div>`,
    { onClose: () => { if (S.tab === 'home') refresh(); } });
  NU.el = el;
  $('#nutab', el).onclick = e => { const b = e.target.closest('[data-t]'); if (b && b.dataset.t !== NU.tab) { NU.tab = b.dataset.t; nuLoad(); } };
  el.addEventListener('click', nuClick);
  await nuLoad();
}
ACT.nutrients = () => openNutrients('day');
ACT.nutrientsWeek = () => openNutrients('week');

async function nuLoad() {
  const el = NU.el;
  $$('#nutab button', el).forEach(b => b.classList.toggle('on', b.dataset.t === NU.tab));
  if (NU.tab === 'day') { NU.data = await GET('/api/nutrients?date=' + NU.day); if (NU.showAll) NU.all = await GET('/api/nutrients/all?date=' + NU.day); }
  else NU.week = await GET('/api/nutrients/week?end=' + NU.day);
  if (!stack.some(s => s.el === el)) return;
  const body = $('#nubody', el), keep = body.dataset.tab === NU.tab ? body.scrollTop : 0;    // stay put on a redraw, top on a tab change
  (NU.tab === 'day' ? nuDrawDay : nuDrawWeek)();
  body.dataset.tab = NU.tab; body.scrollTop = keep;
}

/* one nutrient: name, amount of target, a bar split into food and supplements, and where the number came from */
function nuRow(n, foods) {
  if (n.status === 'tracked') {     // the diet style only tracks this one: an amount, no limit, no bar, no colour
    return `<div class="nrow"><div class="nt"><b>${esc(n.label)}</b><span><b style="color:var(--ink)">${mfmt(n.total, n.unit)}</b> ${n.unit}</span></div>
      <div class="nn" style="margin-top:6px"><span>${n.supp ? `food ${mfmt(n.food, n.unit)} + supplements ${mfmt(n.supp, n.unit)}` : `from ${n.known} of ${n.of} food${n.of > 1 ? 's' : ''}`}</span><span style="font-weight:700">no limit</span></div></div>`;
  }
  const limit = n.kind === 'limit', c = microColor(n);
  const scale = Math.max(1, n.pct || 0), ff = n.target ? (n.food || 0) / n.target : 0, sf = n.target ? (n.supp || 0) / n.target : 0;
  // a limit's bar stops at the limit; whatever is beyond it is a separate segment in the state's colour
  const fin = limit ? Math.min(ff, 1) : ff, sin = limit ? Math.min(sf, 1 - fin) : sf, ov = limit ? Math.max(0, ff + sf - 1) : 0;
  const fw = fin / scale * 100, sw = sin / scale * 100;
  const cover = n.status === 'unknown' ? (foods ? `none of today's ${foods} food${foods > 1 ? 's' : ''} has a value` : 'nothing logged')
    : n.supp ? `food ${n.known ? mfmt(n.food, n.unit) + ` (${n.known} of ${n.of})` : 'unknown'} + supplements ${mfmt(n.supp, n.unit)}`
      : `from ${n.known} of ${n.of} food${n.of > 1 ? 's' : ''}`;
  const word = n.status === 'unknown' ? 'unknown' : limit ? (n.status === 'over' ? 'over limit' : 'under limit') : n.status === 'low' ? 'low' : 'on track';
  return `<div class="nrow"><div class="nt"><b>${esc(n.label)}</b><span><b style="color:${n.status === 'unknown' ? 'var(--muted)' : 'var(--ink)'}">${mfmt(n.total, n.unit)}</b> / ${mfmt(n.target, n.unit)} ${n.unit}${limit ? ' max' : ''}</span></div>
    <div class="nbar ${n.status === 'unknown' ? 'unk' : ''}"><i style="width:${clamp(fw, 0, 100)}%;background:${NU_BAR}"></i><i class="sup" style="width:${clamp(sw, 0, 100 - clamp(fw, 0, 100))}%;background:${NU_BAR}"></i>${ov ? `<i style="width:${clamp(ov / scale * 100, 0, 100)}%;background:${c}"></i>` : ''}${scale > 1 ? `<u style="left:${100 / scale}%"></u>` : ''}</div>
    <div class="nn"><span>${cover}</span><span style="color:${c};font-weight:700">${n.pct == null ? '' : Math.round(n.pct * 100) + '% · '}${word}</span></div></div>`;
}

function nuDrawDay() {
  const d = NU.data, el = NU.el, groups = ['Vitamins', 'Minerals', 'Fats'];
  const cnt = { ok: 0, low: 0, over: 0, unknown: 0, tracked: 0 };
  d.nutrients.forEach(n => cnt[n.status]++);
  const supps = d.supplements;
  $('#nubody', el).innerHTML = `
    <div class="stats3" style="margin-bottom:6px">
      <div class="card stat"><b style="color:var(--good)">${cnt.ok}</b><small>on track</small></div>
      <div class="card stat"><b style="color:var(--warn)">${cnt.low}</b><small>low</small></div>
      <div class="card stat"><b style="color:${cnt.over ? (d.nutrients.some(n => n.status === 'over' && n.pct > 1.5) ? 'var(--danger)' : 'var(--warn)') : 'var(--ink)'}">${cnt.over}</b><small>over limit</small></div></div>
    ${cnt.unknown ? `<p class="note" style="padding:6px 4px 0">${cnt.unknown} unknown: ${d.foods ? 'none of the foods logged has a value for them' : 'nothing is logged for this day'}. Unknown is not zero.</p>` : ''}
    ${d.watch_note ? `<p class="note watch">${esc(d.watch_note)}</p>` : ''}
    ${groups.map(g => `<div class="section"><h3>${g}</h3></div><div class="card" style="padding:6px 16px">${d.nutrients.filter(n => n.group === g).map(n => nuRow(n, d.foods)).join('')}</div>${g === 'Fats' && d.track_note ? `<p class="note" style="padding:8px 4px 0">${esc(d.track_note)}</p>` : ''}`).join('')}
    <p class="note">Solid bar = food, striped = supplements. Low means under 70% of the target. For ${d.nutrients.filter(n => n.kind === 'limit').map(n => n.label.toLowerCase()).join(' and ')} the target is a limit, so under it is good; the part over the limit is shown in amber, or red when far over. Packaged foods, barcodes and labels often list only a few of these, and AI-estimate items have none, so each line says how many of the day's foods it could count.</p>

    <div class="section"><h3>Supplements</h3><button class="btn sm soft" data-nu="addsupp">${icon('plus')}Add</button></div>
    ${supps.length ? `<div class="card list">${supps.map(s => `<div class="li"><button class="k" data-nu="editsupp" data-id="${s.id}" style="text-align:left">${esc(s.name)}
        <small>${esc(suppSummary(s))}${s.daily ? '' : ' · only when ticked'}</small></button>
        <button data-nu="take" data-id="${s.id}" aria-label="Taken ${esc(niceDay(NU.day))}"><i class="sw ${s.taken ? 'on' : ''}"></i></button></div>`).join('')}</div>
      <p class="note">Ticked supplements count towards ${NU.day === today() ? "today's" : "this day's"} totals. Daily ones are ticked every day until you untick them.</p>`
      : `<div class="card empty"><b>No supplements yet</b>Add what you take every day (scan the Supplement Facts panel or type it in). It counts towards your totals, shown apart from food.</div>`}

    <div class="section"><h3>Everything else</h3></div>
    <button class="card servrow" data-nu="all" style="width:100%;text-align:left"><span>Show all nutrients<small class="muted" style="display:block;font-weight:600;font-size:12.5px">Every other nutrient USDA lists for the day's foods</small></span><i class="sw ${NU.showAll ? 'on' : ''}"></i></button>
    ${NU.showAll && NU.all ? nuAll() : ''}
    <p class="note" style="text-align:center">Targets are the US recommended intakes for your age and sex${d.custom_targets ? ' (edited by you)' : ''}. Change them in Settings.</p>`;
}
function suppSummary(s) {
  const parts = MICROS.filter(([k]) => s.micro[k]).map(([k, l, u]) => `${l.replace('Vitamin ', 'Vit ')} ${mfmt(s.micro[k], u)} ${u}`);
  return parts.length ? parts.slice(0, 3).join(' · ') + (parts.length > 3 ? ` · +${parts.length - 3 + (s.other || []).length} more` : '') : (s.other || []).length ? s.other.slice(0, 3).map(o => o.name).join(' · ') : 'no amounts entered';
}
function nuAll() {
  const a = NU.all;
  if (!a.nutrients.length) return `<p class="note">Nothing more to show: ${a.foods ? 'none of the foods logged is a generic USDA entry (packaged foods only carry what is on their label).' : 'no food is logged for this day.'}</p>`;
  const groups = [...new Set(a.nutrients.map(n => n.group))];
  return `<p class="note" style="padding:10px 4px 0">${a.with_data} of ${a.foods} food${a.foods > 1 ? 's' : ''} had a full USDA entry. Amounts only; there are no targets for these.</p>` +
    groups.map(g => `<div class="section" style="margin-top:14px"><h3 style="font-size:15px">${g}</h3></div><div class="card list">${a.nutrients.filter(n => n.group === g).map(n =>
      `<div class="li" style="min-height:44px"><span class="k" style="font-weight:600;font-size:14.5px">${esc(n.name)}${n.known < a.with_data ? `<small>from ${n.known} of ${a.with_data}</small>` : ''}</span><span class="v" style="color:var(--ink)">${mfmt(n.amount, n.unit)} ${esc(n.unit)}</span></div>`).join('')}</div>`).join('');
}

/* seven little bars, one per day; hollow when that day's data was too thin to judge */
function nuSpark(r) {
  return `<div class="spark">${r.days.map(c => {
    const h = c.pct == null ? 3 : clamp(c.pct, 0.04, 1.3) / 1.3 * 30;
    const col = !c.decent ? 'var(--track)' : STATUS_COLOR[r.kind === 'limit' ? (c.pct > 1.5 ? 'far' : c.pct > 1 ? 'over' : 'ok') : (c.pct < 0.7 ? 'low' : 'ok')];
    return `<i title="${c.day}" style="height:${h}px;background:${col}"></i>`;
  }).join('')}<u style="bottom:${1 / 1.3 * 30}px"></u></div>`;
}
function nuDrawWeek() {
  const w = NU.week, el = NU.el;
  const by = s => w.rows.filter(r => r.state === s);
  const gaps = by('gap'), over = by('over'), ok = by('ok'), nd = by('nodata'), tracked = by('tracked').filter(r => r.avg_amount != null);
  const head = (r, text) => `<div class="gh"><div><b>${esc(r.label)}</b><small>${text}</small></div>${nuSpark(r)}</div>`;
  $('#nubody', el).innerHTML = `
    <p class="note" style="padding:2px 4px 8px">${dparse(w.days[0]).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })} – ${dparse(w.days[6]).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })} ·
      ${w.logged_days} of 7 days logged. A day only counts for a nutrient when most of that day's food had a value for it.</p>
    ${w.watch_note ? `<p class="note watch">${esc(w.watch_note)}</p>` : ''}
    ${w.logged_days < 2 ? `<div class="card empty"><b>Not enough days yet</b>Log food on at least two days and this page shows which nutrients keep running low, with foods that would fill the gap.</div>` : ''}
    ${gaps.length ? `<div class="section"><h3>Running low</h3><span class="link">under 70% on most days</span></div>${gaps.map(r => `<div class="card gap">
        ${head(r, `low on ${r.bad_days} of ${r.decent_days} days · average ${Math.round(r.avg_pct * 100)}% of ${mfmt(r.target, r.unit)} ${r.unit}`)}
        ${r.suggestions.length ? `<div class="sug">${r.suggestions.map(s => `<div><span>${esc(s.text)}${s.logged ? ' <em>you eat this</em>' : ''}</span><b>${Math.round(s.pct * 100)}%</b></div>`).join('')}</div>` : '<p class="note" style="padding:8px 0 0">No everyday food stands out for this one.</p>'}
      </div>`).join('')}` : w.logged_days >= 2 ? `<div class="card" style="text-align:center;font-weight:700;margin-bottom:6px">${icon('check')} No nutrient ran low on most days.</div>` : ''}
    ${over.length ? `<div class="section"><h3>Over the limit</h3><span class="link">on most days</span></div>${over.map(r => `<div class="card gap">
        ${head(r, `over on ${r.bad_days} of ${r.decent_days} days · average ${Math.round(r.avg_pct * 100)}% of the ${mfmt(r.target, r.unit)} ${r.unit} limit`)}
        ${r.sources && r.sources.length ? `<div class="sug">${r.sources.map(s => `<div><span>${esc(cap(s.name))}</span><b style="color:var(--ink)">${mfmt(s.amount, r.unit)} ${r.unit}</b></div>`).join('')}</div><p class="note" style="padding:6px 0 0">Where most of it came from this week.</p>` : ''}
      </div>`).join('')}` : ''}
    ${ok.length ? `<div class="section"><h3>On track</h3></div><div class="card" style="padding:4px 16px">${ok.map(r => head(r, `${r.kind === 'limit' ? 'within the limit' : 'at or above 70%'} on ${r.decent_days - r.bad_days} of ${r.decent_days} days · average ${Math.round(r.avg_pct * 100)}%`)).join('')}</div>` : ''}
    ${nd.length && w.logged_days >= 2 ? `<div class="section"><h3>Not enough data</h3></div><p class="note" style="padding:0 4px">${nd.map(r => esc(r.label)).join(', ')}: too few days where the food logged had values for ${nd.length > 1 ? 'these' : 'it'}.</p>` : ''}
    ${tracked.length ? `<div class="section"><h3>Shown without a limit</h3></div><div class="card" style="padding:4px 16px">${tracked.map(r =>
      `<div class="gh"><div><b>${esc(r.label)}</b><small>average ${mfmt(r.avg_amount, r.unit)} ${r.unit} a day over ${r.decent_days} day${r.decent_days > 1 ? 's' : ''}</small></div></div>`).join('')}</div>
      ${w.track_note ? `<p class="note" style="padding:8px 4px 0">${esc(w.track_note)}</p>` : ''}` : ''}
    <p class="note" style="text-align:center">Percentages in the suggestions are of your daily target, for one usual serving.</p>`;
}

async function nuClick(e) {
  const b = e.target.closest('[data-nu]'); if (!b) return;
  try {
    const a = b.dataset.nu;
    if (a === 'take') {
      const s = NU.data.supplements.find(x => x.id === Number(b.dataset.id));
      await POST(`/api/supplements/${s.id}/taken`, { day: NU.day, taken: !s.taken }); await nuLoad();
    } else if (a === 'all') { NU.showAll = !NU.showAll; if (NU.showAll) NU.all = await GET('/api/nutrients/all?date=' + NU.day); nuDrawDay(); }
    else if (a === 'addsupp') addSupplement();
    else if (a === 'editsupp') editSupplement(NU.data.supplements.find(x => x.id === Number(b.dataset.id)));
  } catch (err) { toast(err.message || 'Something went wrong'); }
}

/* ---------- supplements ---------- */
function addSupplement() {
  const el = openSheet(`<h2>Add a supplement</h2>
    <button class="btn" id="spcam">${icon('camera')}Scan the Supplement Facts panel</button>
    <button class="btn ghost" id="sppick" style="margin-top:10px">${icon('image')}Choose a photo of it</button>
    <button class="btn ghost" id="sptype" style="margin-top:10px">${icon('pencil')}Type it in</button>
    <input type="file" id="spf1" accept="image/*" capture="environment" hidden><input type="file" id="spf2" accept="image/*" hidden>
    <p class="note" id="spnote" style="text-align:center">The local model reads the panel; you check the numbers before saving.</p>`, { panel: true });
  $('#spcam', el).onclick = () => $('#spf1', el).click();
  $('#sppick', el).onclick = () => $('#spf2', el).click();
  $('#sptype', el).onclick = async () => { await closeSheet(); setTimeout(() => editSupplement({ name: '', brand: '', serving_label: '', micro: {}, other: [], daily: true }), 40); };
  $('#spf1', el).onchange = $('#spf2', el).onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    $$('button', el).forEach(x => x.disabled = true);
    $('#spnote', el).innerHTML = '<b>Reading the panel…</b> usually 15–30 seconds.';
    try {
      const r = await aiCall('/api/analyze/supplement', { image: await fileToDataUrl(f, 1600) }, n => { if (n > 0) $('#spnote', el).innerHTML = `<b>${waitText(n)}</b>`; });
      await closeSheet();
      setTimeout(() => editSupplement({ name: [r.brand, r.name].filter(Boolean).join(' ') || '', brand: r.brand, serving_label: r.serving_label, micro: r.micro, other: r.other, daily: true, photo: r.photo, _read: r }), 40);
    } catch (err) {
      $$('button', el).forEach(x => x.disabled = false);
      $('#spnote', el).textContent = err.message;
    }
  };
}
function editSupplement(s) {
  const isNew = !s.id;
  const el = openSheet(`${sheetHead(isNew ? 'New supplement' : 'Supplement', isNew ? '' : `<button class="iconbtn" id="spdel" aria-label="Delete">${icon('trash')}</button>`)}
    <div class="body">
      ${s._read ? `<div class="callout">Read from your photo by ${esc(s._read.model)} in ${Math.round(s._read.ms / 1000)} s. Check each number against the bottle.${s._read.notes.length ? '<br>' + s._read.notes.map(esc).join('<br>') : ''}</div>` : ''}
      ${s.photo ? `<img class="edphoto" src="/photos/${s.photo}" alt="" style="object-fit:contain;background:var(--card);aspect-ratio:16/10">` : ''}
      <label class="field"><span>Name</span><input class="inp" id="spname" value="${esc(s.name)}" maxlength="60" placeholder="Multivitamin"></label>
      <label class="field"><span>One dose is</span><input class="inp" id="spserv" value="${esc(s.serving_label || '')}" maxlength="40" placeholder="1 tablet"></label>
      <button class="card servrow" id="spdaily" style="width:100%;text-align:left;margin-bottom:6px"><span>Taken every day<small class="muted" style="display:block;font-weight:600;font-size:12.5px">Counted each day unless you untick it that day</small></span><i class="sw ${s.daily ? 'on' : ''}"></i></button>
      <div class="section"><h3>Amounts per dose</h3><span class="link">leave blank if none</span></div>
      <div class="grid2">${MICROS.map(([k, l, u]) => `<label class="field"><span>${l} (${u})</span><input class="inp" data-m="${k}" type="number" inputmode="decimal" value="${s.micro[k] ?? ''}" placeholder="–"></label>`).join('')}</div>
      ${(s.other || []).length ? `<div class="section"><h3>Also in it</h3><span class="link">not counted</span></div><p class="note" style="padding:0 4px">${s.other.map(o => `${esc(o.name)} ${mfmt(o.amount, 'mg')} ${esc(o.unit)}`).join(' · ')}</p>` : ''}
    </div>
    <div class="foot"><button class="btn" id="spsave">${isNew ? 'Add supplement' : 'Save'}</button></div>`);
  let daily = !!s.daily;
  $('#spdaily', el).onclick = () => { daily = !daily; $('#spdaily .sw', el).classList.toggle('on', daily); };
  $('#spsave', el).onclick = async () => {
    const name = $('#spname', el).value.trim();
    if (!name) return toast('Give it a name');
    const micro = {};
    $$('[data-m]', el).forEach(i => { if (i.value !== '') micro[i.dataset.m] = Math.max(0, Number(i.value) || 0); });
    const body = { name, brand: s.brand || '', serving_label: $('#spserv', el).value.trim(), micro, other: s.other || [], daily, photo: s.photo || null, start_day: isNew ? NU.day : undefined };
    if (isNew) await POST('/api/supplements', body); else await PUT('/api/supplements/' + s.id, body);
    await closeSheet(); toast(isNew ? 'Supplement added' : 'Saved'); await nuLoad();
  };
  const del = $('#spdel', el);
  if (del) del.onclick = async () => {
    if (!await confirmPanel('Delete this supplement?', 'It stops counting on every day, past days included.', 'Delete')) return;
    await DEL('/api/supplements/' + s.id); await closeSheet(); toast('Deleted'); await nuLoad();
  };
}

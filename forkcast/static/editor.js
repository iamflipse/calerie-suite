/* The meal editor: every item is editable, and shows where its numbers came from
   (USDA match, branded entry, nutrition label, barcode, my own food, or AI estimate). */
'use strict';
const ED = { meal: null, opts: {}, el: null, micros: false, shares: {} };
const XTRA = ['fiber', 'sugar', 'sodium'];           // may be unknown (null) for an item
const rnd = (v, k) => k === 'kcal' || k === 'sodium' ? Math.round(v) : Math.round(v * 10) / 10;

function shortName(desc) {
  const parts = String(desc).split(',').map(s => s.trim()).filter(s => s && !/^(NFS|NS as to|all commercial|commercially)/i.test(s));
  return parts.slice(0, 3).join(', ').toLowerCase().slice(0, 60);
}
function applyPer100(it) {
  const m = it.match, k = (Number(it.grams) || 0) / 100;
  for (const n of NUT7) it[n] = m[n] == null ? (XTRA.includes(n) ? null : 0) : rnd(m[n] * k, n);
  it.micro = microFor(m.micro, Number(it.grams) || 0);
  return it;
}
function matchOf(f) {
  return { fdc_id: f.fdc_id || null, description: f.description, dataset: f.dataset, brand: f.brand || '', liquid: !!f.liquid, g_per_ml: f.g_per_ml || null,
    kcal: f.kcal, protein: f.protein,
    carbs: f.carbs, fat: f.fat, fiber: f.fiber ?? null, sugar: f.sugar ?? null, sodium: f.sodium ?? null, micro: f.micro || null };
}
function itemFromFood(f, source = 'usda') {
  // the default amount is the first household serving (the server lists the ordinary one first: a cup of
  // milk, one egg, a slice of bread). With none: a cup for a drink, 100 g for anything else.
  const p = (f.portions || []).find(x => x.grams > 0) || (f.liquid ? { label: '1 cup', grams: Math.round(CUP_ML * (f.g_per_ml || 1)) } : null);
  return applyPer100({
    name: source === 'usda' ? shortName(f.description) : f.description, brand: f.brand || '', portion: p ? p.label : '100 g', grams: p ? p.grams : 100, qty: 1,
    liquid: !!f.liquid, g_per_ml: f.g_per_ml || null,
    confidence: null, source, method: '', ai: null, _portions: f.portions || [], match: matchOf(f),
  });
}
/* One of "my foods": numbers are per serving, as printed on its label. */
function itemFromCustom(c) {
  return { name: c.name, brand: c.brand || '', portion: c.serving_label || '1 serving', grams: c.grams || 0, qty: 1, kcal: c.kcal, protein: c.protein,
    carbs: c.carbs, fat: c.fat, fiber: c.fiber, sugar: c.sugar, sodium: c.sodium, micro: c.micro || null, confidence: null, source: 'custom', method: '', match: null, ai: null };
}
function customItem(name) {
  return { name: name || 'My food', brand: '', portion: '', grams: 100, qty: 1, kcal: 0, protein: 0, carbs: 0, fat: 0, fiber: null, sugar: null, sodium: null, micro: null,
    confidence: null, source: 'manual', method: '', match: null, ai: null };
}
function mealTotals(m) {
  const t = {}, partial = {};
  for (const k of NUT7) t[k] = 0;
  for (const i of m.items) for (const k of NUT7) {
    if (i[k] == null) partial[k] = true;
    t[k] += (Number(i[k]) || 0) * (Number(i.qty) || 0);
  }
  for (const k of NUT7) t[k] *= m.servings;
  t.partial = partial;       // which nutrients are missing for at least one item
  return t;
}
/* The meal's vitamins and minerals: total per nutrient and how many of its items had a value. */
function mealMicros(m) {
  const out = {};
  for (const [k] of MICROS) {
    let total = 0, known = 0;
    for (const i of m.items) { const v = i.micro && i.micro[k]; if (v != null) { total += v * (Number(i.qty) || 0); known++; } }
    out[k] = { total: total * m.servings, known };
  }
  return out;
}
function mealMicroHtml(m) {
  const mm = mealMicros(m), tg = S.profile.micro_targets || {}, n = m.items.length;
  if (!MICROS.some(([k]) => mm[k].known)) return `<p class="note" style="padding:0 4px">No vitamin or mineral data for ${n > 1 ? 'these foods' : 'this food'}. ${m.items.some(i => i.source === 'ai') ? 'AI-estimate items have none.' : 'Packaged foods and typed-in items often have none.'}</p>`;
  return `<div class="card" style="padding:4px 16px">${MICROS.map(([k, l, u, kind]) => {
    const x = mm[k], pct = x.known && tg[k] && !(S.profile.track_only || []).includes(k) ? x.total / tg[k] : null;     // no % for a nutrient the diet only tracks
    return `<div class="mrow"><span>${l}${x.known && x.known < n ? `<small>${x.known} of ${n} foods</small>` : ''}</span>
      <span class="a">${x.known ? mfmt(x.total, u) + ' ' + u : '<em>unknown</em>'}</span>
      <span class="p" style="color:${pct == null ? 'var(--faint)' : kind === 'limit' ? (pct > 1.5 ? 'var(--danger)' : pct > 1 ? 'var(--warn)' : 'var(--muted)') : pct >= 0.2 ? 'var(--good)' : 'var(--muted)'}">${pct == null ? '' : Math.round(pct * 100) + '%'}</span></div>`;
  }).join('')}</div><p class="note">% of your daily target${MICROS.some(([k]) => mm[k].known && mm[k].known < n) ? '. Where it says "2 of 3 foods", the rest had no value, so the real figure is higher' : ''}.</p>`;
}
function srcTag(it) {
  const m = it.match;
  if (it.source === 'usda' && m) {
    return m.dataset === 'USDA Branded' ? `<span class="tag usda">${icon('check')}Branded</span><em>${esc((m.brand ? m.brand + ' · ' : '') + m.description)}</em>`
      : `<span class="tag usda">${icon('check')}USDA</span><em>${esc(m.description)}</em>`;
  }
  if (it.source === 'ai') return `<span class="tag ai">${icon('spark')}AI estimate</span><em>no close USDA match</em>`;
  if (it.source === 'barcode') return `<span class="tag off">${icon('barcode')}${esc((m && m.dataset) || 'Open Food Facts')}</span>`;
  if (it.source === 'label') return `<span class="tag off">${icon('tag')}Nutrition label</span><em>read from the photo</em>`;
  if (it.source === 'custom') return `<span class="tag off">${icon('bookmark')}My food</span>`;
  return `<span class="tag">${icon('pencil')}Your numbers</span>`;
}
const usesPer100 = it => it.match && (it.source === 'usda' || it.source === 'barcode');

function openEditor(meal, opts = {}) {
  ED.meal = meal; ED.opts = opts; ED.micros = false; ED.shares = {};
  const isNew = !meal.id;
  ED.el = openSheet(`<div class="head"><button class="iconbtn" data-act="close" aria-label="Back">${icon('left')}</button>
      <h2>${isNew ? (meal._label ? 'Check the label' : 'Check your meal') : 'Edit meal'}</h2>
      ${isNew ? '<span style="width:44px"></span>' : `<button class="iconbtn" data-act="edDelete" aria-label="Delete meal">${icon('trash')}</button>`}</div>
    <div class="body" id="edbody"></div>
    <div class="foot"><button class="btn" data-act="edSave" id="edsave"></button></div>`);
  edRender();
  if (opts.openItem != null) setTimeout(() => openItem(opts.openItem), 320);
}

/* How much of the day's target this one meal is. A goal never warns; a budget or a limit warns only when this
   single meal is already past it (red only when far past a limit). */
function shareOfDay(k, v, lead = '') {
  const tg = (S.profile.targets || {})[k];
  if (!tg || !v) return '';
  const p = v / tg, kind = k === 'kcal' ? 'budget' : kindOf(k);
  if (kind === 'track') return '';
  const tone = kind === 'goal' ? (p >= 1 ? 'good' : '') : kind === 'limit' ? (p > 1.5 ? 'bad' : p > 1 ? 'warn' : '') : p > 1.1 ? 'warn' : '';
  return `<em class="pc ${tone ? 'tone-' + tone : ''}">${lead}${Math.round(p * 100)}%${lead ? '' : ' of ' + (kind === 'goal' ? 'goal' : kind === 'limit' ? 'limit' : 'day')}</em>`;
}

function edRender() {
  const m = ED.meal, t = mealTotals(m), el = ED.el, L = m._label;
  const d = new Date(m.ts), usdaN = m.items.filter(i => i.source === 'usda').length, aiN = m.items.filter(i => i.source === 'ai').length;
  const x = (k, u) => `<div><b>${t.partial[k] && !t[k] ? '–' : fmt(t[k]) + (t.partial[k] ? '+' : '')}</b>${u}${shareOfDay(k, t[k])}</div>`;
  $('#edbody', el).innerHTML = `
    ${m.photo ? `<img class="edphoto" src="/photos/${m.photo}" alt="" ${L ? 'style="object-fit:contain;background:var(--card);aspect-ratio:16/10"' : ''}>` : ''}
    <div class="ednamerow"><input class="edname" id="edname" value="${esc(m.name)}" placeholder="Name this meal" maxlength="80">
      <button class="iconbtn ${m.saved ? 'on' : ''}" data-act="edStar" aria-label="Save for later">${icon('bookmark')}</button></div>
    <div class="edmeta"><span>${esc(niceDay(m.day))}</span>
      <input type="time" id="edtime" class="tag" style="border:0;font-weight:700" value="${pad(d.getHours())}:${pad(d.getMinutes())}">
      ${m.health ? `<span class="tag">Health ${m.health}/10</span>` : ''}</div>
    <div class="totals">
      <div><b>${fmt(t.kcal)}</b><small>kcal</small>${shareOfDay('kcal', t.kcal)}</div>
      ${MACROS.map(([k, l, c]) => `<div><b>${fmt(t[k])}<span style="font-size:13px">g</span></b><small><i class="dot" style="background:${c}"></i>${l}</small>${k === 'carbs' && S.profile.net_carbs ? shareOfDay(k, carbsOf(t), `${fmt(carbsOf(t))}g net · `) : shareOfDay(k, t[k])}</div>`).join('')}</div>
    <div class="mini3">${x('fiber', 'g fibre')}${x('sugar', 'g sugar')}${x('sodium', 'mg sodium')}</div>
    <div class="card servrow"><span>Servings eaten${L && L.per_container ? `<small class="muted" style="display:block;font-weight:600;font-size:12.5px">${r1(L.per_container)} in the pack</small>` : ''}</span><div class="stepper">
      <button class="rbtn" data-act="edServ" data-d="-0.5">−</button><b>${r1(m.servings)}</b><button class="rbtn" data-act="edServ" data-d="0.5">+</button></div></div>
    ${L ? `<button class="card servrow" data-act="edKeep" style="width:100%;margin-top:8px;text-align:left"><span>Save to My foods<small class="muted" style="display:block;font-weight:600;font-size:12.5px">Log it again without the photo</small></span><i class="sw ${L.keep ? 'on' : ''}"></i></button>` : ''}
    ${!m.id && (S.family || []).length > 1 ? `<div class="section" style="margin-top:16px"><h3>Family meal</h3><span class="link">also log it for…</span></div>
      <div class="card list">${S.family.filter(f => f.id !== S.profile.id).map(f => `<div class="li" style="padding-right:8px">${avatar(f)}<span class="k">${esc(f.name)}<small>${ED.shares[f.id] ? fmt(t.kcal / m.servings * ED.shares[f.id]) + ' kcal' : 'not included'}</small></span>
        <div class="stepper"><button class="rbtn" data-act="edShare" data-id="${f.id}" data-d="-0.5">−</button><b>${ED.shares[f.id] ? r1(ED.shares[f.id]) : '–'}</b><button class="rbtn" data-act="edShare" data-id="${f.id}" data-d="0.5">+</button></div></div>`).join('')}</div>
      <p class="note">Each person gets the meal in their own log with their own servings. It only works for people who allow family meals.</p>` : ''}
    ${L && L.notes && L.notes.length ? `<div class="callout" style="margin-top:10px">${L.notes.map(esc).join('<br>')}</div>` : ''}
    <div class="section"><h3>${L ? 'Per serving' : "What's in it"}</h3><span class="link">${m.items.length && !L ? `${usdaN} USDA${aiN ? ` · ${aiN} AI` : ''}` : ''}</span></div>
    ${m.items.map((it, i) => `<button class="card item" data-act="edItem" data-i="${i}"><div class="l">
        <div class="n">${esc(it.name)}</div>
        <div class="s">${it.grams ? (it.source === 'label' || it.source === 'custom' ? fmt(it.grams) + ' g' : amountText(it)) : ''}${Number(it.qty) !== 1 ? ' × ' + r1(it.qty) : ''}${it.portion ? (it.grams ? ' · ' : '') + esc(it.portion) : ''}${it.method ? ' · ' + esc(it.method) : ''}</div>
        <div class="src">${srcTag(it)}</div></div>
      <div class="k"><b>${fmt(it.kcal * it.qty)}</b><small>kcal</small></div>${icon('right')}</button>`).join('') ||
      `<div class="card empty"><b>No items yet</b>Add a food to start.</div>`}
    <div class="rowbtns"><button class="btn soft" data-act="edAdd">${icon('plus')}Add food</button>
      ${m.photo && !L && m.source === 'photo' ? `<button class="btn soft" data-act="edFix">${icon('spark')}Fix with AI</button>` : ''}</div>
    ${m.items.length ? `<button class="section" data-act="edMicros" style="width:calc(100% - 8px);text-align:left"><h3>Vitamins and minerals</h3><span class="link">${ED.micros ? 'hide' : 'show'}</span></button>${ED.micros ? mealMicroHtml(m) : ''}` : ''}
    ${L ? `<p class="note">Read off the label by ${esc(L.model)} in ${Math.round(L.ms / 1000)} s. Check the numbers against the pack, tap the item to correct any, then choose how many servings you ate.</p>` : ''}
    ${m._ai ? `<p class="note">${aiN ? `<b>${aiN}</b> ${aiN > 1 ? 'items use' : 'item uses'} the AI's own estimate because nothing in the USDA database was close enough. Tap ${aiN > 1 ? 'one' : 'it'} to look it up yourself.<br>` : ''}
      Foods and portions by ${esc(m._ai.model)} in ${Math.round(m._ai.ms / 1000)} s. Calories, macros, fibre, sugar and sodium are USDA values per 100 g × the grams shown. Tap any item to change it.</p>` : ''}`;
  $('#edsave', el).innerHTML = `${m.id ? 'Save changes' : 'Log meal'} · ${fmt(t.kcal)} kcal`;
  $('#edsave', el).disabled = !m.items.length;
  $('#edname', el).oninput = e => { m.name = e.target.value; if (L && m.items.length === 1) m.items[0].name = e.target.value; };
  $('#edtime', el).onchange = e => {
    const [h, mi] = e.target.value.split(':').map(Number);
    if (isNaN(h)) return;
    const z = dparse(m.day); z.setHours(h, mi, 0, 0); m.ts = z.getTime();
  };
}

ACT.edServ = b => { const m = ED.meal; m.servings = clamp(Math.round((m.servings + Number(b.dataset.d)) * 2) / 2, 0.5, 20); edRender(); };
ACT.edStar = () => { ED.meal.saved = !ED.meal.saved; edRender(); toast(ED.meal.saved ? 'Kept in Saved' : 'Removed from Saved'); };
ACT.edMicros = () => { ED.micros = !ED.micros; edRender(); if (ED.micros) setTimeout(() => $('#edbody', ED.el).scrollBy({ top: 260, behavior: 'smooth' }), 60); };
ACT.edShare = b => { const id = b.dataset.id; ED.shares[id] = clamp((ED.shares[id] || 0) + Number(b.dataset.d), 0, 20); edRender(); };
ACT.edKeep = () => { ED.meal._label.keep = !ED.meal._label.keep; edRender(); };
ACT.edItem = b => openItem(Number(b.dataset.i));
ACT.edAdd = () => openSearch({
  title: 'Add food', allowCustom: true,
  onPick: f => { ED.meal.items.push(f.blank ? customItem(f.name) : f.custom ? itemFromCustom(f) : itemFromFood(f)); edRender(); if (f.blank) openItem(ED.meal.items.length - 1); },
});
ACT.edFix = () => {
  const m = ED.meal;
  const el = openSheet(`<h2>What did I get wrong?</h2>
    <textarea class="inp" id="fx" placeholder="It's turkey not chicken, and there were two slices of toast" style="height:110px"></textarea>
    <button class="btn" id="fxgo" style="margin-top:12px">${icon('spark')}Check the photo again</button>`, { panel: true });
  setTimeout(() => $('#fx', el).focus(), 300);
  $('#fxgo', el).onclick = async () => {
    const hint = $('#fx', el).value.trim();
    if (!hint) return toast('Tell me what to fix');
    await closeSheet(2);        // the hint panel and the editor
    setTimeout(() => openAnalyzing({ photo: m.photo, hint, meal: m }), 60);
  };
};
function customBody(it, photo) {
  return { name: it.name, brand: it.brand || '', serving_label: it.portion || (it.grams ? it.grams + ' g' : '1 serving'), grams: it.grams || 0,
    kcal: it.kcal, protein: it.protein, carbs: it.carbs, fat: it.fat, fiber: it.fiber, sugar: it.sugar, sodium: it.sodium, micro: it.micro || null,
    source: it.source === 'label' ? 'label' : 'manual', photo: photo || null };
}
ACT.edSave = async b => {
  const m = ED.meal;
  b.disabled = true;
  let saved;
  try {
    const body = { ...m, items: m.items.map(({ _portions, alts, ...i }) => i) };
    delete body._ai; delete body._label;
    saved = m.id ? await PUT('/api/meals/' + m.id, body) : await POST('/api/meals', body);
    if (m._label && m._label.keep) for (const it of m.items) if (it.source === 'label') await POST('/api/custom-foods', customBody(it, m.photo));
  } catch (e) { b.disabled = false; throw e; }
  mirrorMeal(saved);       // my own meal only; a family member's copy is mirrored by their own phone, never mine
  let also = '';
  const shares = Object.entries(ED.shares).filter(([, v]) => v > 0).map(([id, v]) => ({ profile_id: Number(id), servings: v }));
  if (!m.id && shares.length) {
    try {
      const body = { ...m, items: m.items.map(({ _portions, alts, ...i }) => i) };
      delete body._ai; delete body._label;
      const r = await POST('/api/family-meal', { meal: body, shares });
      const yes = r.results.filter(x => x.ok).map(x => x.name), no = r.results.filter(x => !x.ok);
      also = (yes.length ? ' · also for ' + yes.join(', ') : '') + (no.length ? ` · not for ${no.map(x => x.name + ' (' + x.why + ')').join(', ')}` : '');
    } catch (e) { also = ' · family copies failed: ' + e.message; }
  }
  await closeAllSheets();
  S.tab = 'home';
  await loadDay(m.day); render();
  toast(`${m.id ? 'Saved' : 'Logged'} · ${fmt(saved.kcal)} kcal${m._label && m._label.keep ? ' · kept in My foods' : ''}${also}`, also ? 4200 : 2400);
};
ACT.edDelete = async () => {
  if (!await confirmPanel('Delete this meal?', 'It will be removed from your day.', 'Delete')) return;
  await DEL('/api/meals/' + ED.meal.id);
  await closeAllSheets();
  await refresh(); toast('Meal deleted');
};

/* Change an item's weight. USDA/barcode items recompute from per-100 g; others scale in proportion.
   The stored AI estimate is scaled too, so it always describes the current amount. */
function setGrams(it, g) {
  const old = Number(it.grams) || 0, scale = old > 0 ? g / old : 1;
  if (it.ai) for (const k of ['kcal', 'protein', 'carbs', 'fat']) it.ai[k] = rnd(it.ai[k] * scale, k);
  if (usesPer100(it)) { it.grams = g; applyPer100(it); return; }
  for (const k of NUT7) if (it[k] != null) it[k] = rnd(it[k] * scale, k);
  if (it.micro) for (const [k] of MICROS) if (it.micro[k] != null) it.micro[k] = Math.round(it.micro[k] * scale * 1000) / 1000;
  it.grams = g;
}

/* ---------- one item ---------- */
function openItem(i) {
  const it = ED.meal.items[i];
  if (!it) return;
  const el = openSheet(`${sheetHead('Edit food', `<button class="iconbtn" id="itdel" aria-label="Remove">${icon('trash')}</button>`)}
    <div class="body" id="itbody"></div><div class="foot"><button class="btn" data-act="close">Done</button></div>`, { onClose: edRender });
  $('#itdel', el).onclick = async () => { ED.meal.items.splice(i, 1); await closeSheet(); };
  const per = m => `per 100 g: ${fmt(m.kcal)} kcal · P ${r1(m.protein)} · C ${r1(m.carbs)} · F ${r1(m.fat)}`;
  const draw = () => {
    const m = it.match;
    let src;
    if (it.source === 'usda' && m) {
      src = `<span class="tag usda">${icon('check')}${m.dataset === 'USDA Branded' ? 'Branded product' : 'USDA match'}</span><div class="d">${esc((m.brand ? m.brand + ' · ' : '') + m.description)}</div>
        <div class="p">${esc(m.dataset || '')} · ${per(m)}</div>
        <div class="acts"><button class="btn sm soft" id="itchg">${icon('swap')}Change match</button>
        ${it.ai ? `<button class="btn sm soft" id="itai">Use AI estimate (${fmt(it.ai.kcal)} kcal)</button>` : ''}</div>`;
    } else if (it.source === 'ai') {
      src = `<span class="tag ai">${icon('spark')}AI estimate</span><div class="d">No close match in the USDA database</div>
        <div class="p">These numbers are the model's own guess, so treat them as rough. Fibre, sugar and sodium are unknown.</div>
        <div class="acts"><button class="btn sm soft" id="itchg">${icon('search')}Find it in USDA</button></div>`;
    } else if (it.source === 'barcode' && m) {
      src = `<span class="tag off">${icon('barcode')}${esc(m.dataset || 'Open Food Facts')}</span><div class="d">${esc(m.description)}</div><div class="p">${per(m)}</div>`;
    } else if (it.source === 'label') {
      src = `<span class="tag off">${icon('tag')}Nutrition label</span><div class="p" style="margin-top:8px">Read from your photo, per serving. Correct anything that does not match the pack.</div>`;
    } else if (it.source === 'custom') {
      src = `<span class="tag off">${icon('bookmark')}My food</span><div class="p" style="margin-top:8px">One of your saved foods, per serving.</div>`;
    } else {
      src = `<span class="tag">${icon('pencil')}Your numbers</span><div class="p" style="margin-top:8px">Typed in by hand.</div>
        <div class="acts"><button class="btn sm soft" id="itchg">${icon('search')}Find it in USDA</button></div>`;
    }
    const ports = (it._portions || []).filter(p => p.grams);
    const perServing = it.source === 'label' || it.source === 'custom';
    const unit = unitOf(it), units = unitsFor(it);
    // a chip says its weight in the unit in use, unless the label already is that unit ("1 cup", "1 fl oz")
    const chip = p => esc(p.label) + (p.label.toLowerCase().replace('.', '') === '1 ' + UNIT_LABEL[unit] ? '' : ' · ' + amountText(it, p.grams));
    $('#itbody', el).innerHTML = `
      <label class="field"><span>Name</span><input class="inp" id="itname" value="${esc(it.name)}" maxlength="60"></label>
      <div class="grid2">${perServing
        ? `<label class="field"><span>Serving weight (g)</span><input class="inp" id="itg" type="number" inputmode="decimal" value="${it.grams || ''}" placeholder="–"></label>`
        : `<div class="field"><span>Amount</span><div class="amt"><input class="inp" id="itg" type="number" inputmode="decimal" value="${it.grams ? amountIn(it) : ''}" placeholder="–" aria-label="Amount">
            <select class="inp" id="itu" aria-label="Unit">${units.map(u => `<option value="${u}" ${u === unit ? 'selected' : ''}>${UNIT_LABEL[u]}</option>`).join('')}</select></div></div>`}
        <div class="field"><span>How many</span><div class="card" style="height:54px;border-radius:16px;padding:0 5px;display:flex;align-items:center;justify-content:space-between;box-shadow:none;border:1.5px solid var(--line)">
          <button class="rbtn" id="itqm" style="border:0">−</button><b id="itq" style="font-size:18px">${r1(it.qty)}</b><button class="rbtn" id="itqp" style="border:0">+</button></div></div></div>
      ${ports.length ? `<div class="portions">${ports.map((p, j) => `<button data-p="${j}">${perServing ? esc(p.label) + ' · ' + fmt(p.grams) + ' g' : chip(p)}</button>`).join('')}</div>` : ''}
      <div class="srcbox">${src}</div>
      <div class="grid4">${[['kcal', 'Calories'], ['protein', 'Protein g'], ['carbs', 'Carbs g'], ['fat', 'Fat g']].map(([k, l]) =>
        `<label class="field"><span>${l}</span><input class="inp" data-n="${k}" type="number" inputmode="decimal" value="${k === 'kcal' ? Math.round(it[k]) : r1(it[k])}"></label>`).join('')}</div>
      <div class="grid3">${[['fiber', 'Fibre g'], ['sugar', 'Sugar g'], ['sodium', 'Sodium mg']].map(([k, l]) =>
        `<label class="field"><span>${l}</span><input class="inp" data-n="${k}" type="number" inputmode="decimal" value="${it[k] == null ? '' : k === 'sodium' ? Math.round(it[k]) : r1(it[k])}" placeholder="–"></label>`).join('')}</div>
      <p class="note" style="padding-top:0">${perServing ? 'For one serving' : `For ${amountText(it)}${unit === 'g' ? '' : ' (' + fmt(it.grams) + ' g)'}`}${Number(it.qty) !== 1 ? `, counted ${r1(it.qty)} times = <b>${fmt(it.kcal * it.qty)} kcal</b>` : ''}. ${usesPer100(it) ? 'Typing your own numbers replaces the database values.' : ''}</p>
      <button class="btn soft" id="itkeep" style="min-height:48px;font-size:15px">${icon('bookmark')}Save to My foods</button>`;
    $('#itname', el).oninput = e => { it.name = e.target.value; };
    $('#itg', el).oninput = e => {
      const typed = Number(e.target.value) || 0;
      if (perServing) { it.grams = clamp(typed, 0, 5000); return; }          // the label's numbers are per serving whatever it weighs
      setGrams(it, clamp(Math.round(typed * gramsPer(it, unit) * 10) / 10, 0, 5000));   // typed in the chosen unit, kept in grams
      it.portion = '';
      $$('[data-n]', el).forEach(n => { const k = n.dataset.n; n.value = it[k] == null ? '' : k === 'kcal' || k === 'sodium' ? Math.round(it[k]) : r1(it[k]); });
    };
    $('#itg', el).onchange = draw;
    if ($('#itu', el)) $('#itu', el).onchange = e => { it.unit = e.target.value; draw(); };   // same amount, shown in another unit
    const q = d => { it.qty = clamp(Math.round((Number(it.qty) + d) * 2) / 2, 0.5, 30); draw(); };
    $('#itqm', el).onclick = () => q(-0.5); $('#itqp', el).onclick = () => q(0.5);
    $$('[data-p]', el).forEach(b => b.onclick = () => { const p = ports[Number(b.dataset.p)]; setGrams(it, p.grams); it.portion = p.label; draw(); });
    $$('[data-n]', el).forEach(n => n.onchange = () => {
      const k = n.dataset.n;
      it[k] = n.value === '' && XTRA.includes(k) ? null : Math.max(0, Number(n.value) || 0);
      if (usesPer100(it) || it.source === 'ai') { it.source = 'manual'; it.match = null; }
      draw();
    });
    $('#itkeep', el).onclick = async () => {
      if (!it.name.trim()) return toast('Give it a name first');
      await POST('/api/custom-foods', customBody(it, null)); toast('Saved to My foods');
    };
    const chg = $('#itchg', el);
    if (chg) chg.onclick = () => openSearch({
      title: 'Pick the entry', q: (it.brand ? it.brand + ' ' : '') + it.name, alts: it.alts, noCustom: true,
      onPick: f => {
        it.match = matchOf(f); it.source = 'usda'; it.brand = f.brand || it.brand; it._portions = f.portions || [];
        it.liquid = !!f.liquid; it.g_per_ml = f.g_per_ml || null;
        applyPer100(it); draw();
      },
    });
    const ai = $('#itai', el);
    if (ai) ai.onclick = () => {
      for (const n of ['kcal', 'protein', 'carbs', 'fat']) it[n] = it.ai[n];
      for (const n of XTRA) it[n] = null;
      it.source = 'ai'; it.match = null; it.micro = null; draw();
    };
  };
  draw();
  // household servings for the matched USDA food
  if (it.source === 'usda' && it.match && it.match.fdc_id && !(it._portions && it._portions.length)) {
    GET('/api/foods/' + it.match.fdc_id).then(f => { if (f.portions && f.portions.length) { it._portions = f.portions; draw(); } }).catch(() => {});
  }
}

/* ---------- search: my foods, USDA generic, USDA branded (manual entry, add food, change a match) ---------- */
function openSearch({ title, q = '', onPick, allowCustom = false, alts = null, noCustom = false }) {
  const el = openSheet(`${sheetHead(title)}
    <div class="body"><div class="searchbar">${icon('search')}<input id="sq" placeholder="Food, brand or chain" value="${esc(q)}" autocomplete="off" autocapitalize="off" enterkeyhint="search"></div>
      <div id="sres"></div></div>`);
  const inp = $('#sq', el), out = $('#sres', el);
  let seq = 0, pool = [], t;
  const row = f => {
    const i = pool.push(f) - 1;
    if (f.custom) {
      return `<button class="card res" data-f="${i}"><b>${esc(f.name)}</b>
        <div class="m"><strong>${fmt(f.kcal)} kcal</strong><span>per ${esc(f.serving_label || 'serving')}</span><span>P ${r1(f.protein)}</span><span>C ${r1(f.carbs)}</span><span>F ${r1(f.fat)}</span></div>
        <div class="m" style="margin-top:4px;font-weight:600"><span>My food${f.brand ? ' · ' + esc(f.brand) : ''}</span></div></button>`;
    }
    const p = f.portions && f.portions[0];
    return `<button class="card res" data-f="${i}"><b>${esc(f.description)}</b>
      <div class="m"><strong>${fmt(f.kcal)} kcal</strong><span>per 100 g</span><span>P ${r1(f.protein)}</span><span>C ${r1(f.carbs)}</span><span>F ${r1(f.fat)}</span></div>
      <div class="m" style="margin-top:4px;font-weight:600"><span>${esc(f.brand || f.dataset)}</span>${p && p.grams ? `<span>${esc(p.label)} = ${fmt(p.grams)} g</span>` : ''}</div></button>`;
  };
  const head = (label, n) => `<div class="section" style="margin:14px 4px 8px"><h3 style="font-size:15px">${label}</h3><span class="link">${n}</span></div>`;
  const run = async () => {
    const term = inp.value.trim(), my = ++seq;
    pool = [];
    if (!term) {
      out.innerHTML = alts && alts.length ? `<p class="note" style="padding:0 6px 10px">Other close entries</p>${alts.map(row).join('')}`
        : `<p class="note" style="text-align:center;padding-top:30px">Type a food, a brand or a chain: “banana”, “chobani yogurt”, “big mac”…</p>`;
      return;
    }
    let r;
    try { r = await GET('/api/foods?q=' + encodeURIComponent(term)); } catch (e) { out.innerHTML = `<p class="note">${esc(e.message)}</p>`; return; }
    if (my !== seq) return;
    const mine = noCustom ? [] : r.custom, any = mine.length + r.foods.length + r.branded.length;
    out.innerHTML = (any ? '' : `<p class="note" style="text-align:center;padding:24px 0 10px">Nothing matches “${esc(term)}”.</p>`) +
      (mine.length ? head('My foods', mine.length) + mine.map(row).join('') : '') +
      (r.foods.length ? head('USDA foods', 'generic and chains') + r.foods.slice(0, r.branded.length ? 8 : 20).map(row).join('') : '') +
      (r.branded.length ? head('Branded products', 'USDA Branded') + r.branded.map(row).join('') : '') +
      (allowCustom ? `<button class="btn soft" data-blank="1" style="margin-top:12px">${icon('pencil')}Add “${esc(term)}” with my own numbers</button>` : '');
  };
  inp.oninput = () => { clearTimeout(t); t = setTimeout(run, 180); };
  out.onclick = async e => {
    const c = e.target.closest('[data-blank]'), b = e.target.closest('[data-f]');
    if (!c && !b) return;
    const pick = c ? { blank: true, name: inp.value.trim() } : pool[Number(b.dataset.f)];
    await closeSheet();
    setTimeout(() => {
      if (pick.blank && !ED.meal_open()) openEditor(newMeal('manual', [customItem(pick.name)], pick.name), { openItem: 0 });
      else onPick(pick);
    }, 40);
  };
  run();
  if (!q) setTimeout(() => inp.focus(), 320);
}
ED.meal_open = () => !!(ED.el && stack.some(s => s.el === ED.el));

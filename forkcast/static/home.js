/* Home: calories-left ring, macros, nutrients, activity, water, meals, week strip, and the + menu. */
'use strict';
const MACROS = [['protein', 'Protein', 'var(--protein)'], ['carbs', 'Carbs', 'var(--carbs)'], ['fat', 'Fat', 'var(--fat)']];
// fibre is a goal to reach; sugar and sodium are limits to stay under (see nutState in core.js)
const EXTRAS = [['fiber', 'Fibre', 'var(--fiber)', 'g'], ['sugar', 'Sugar', 'var(--sugar)', 'g'], ['sodium', 'Sodium', 'var(--sodium)', 'mg']];
const CUP = 250;

function renderHome(el) {
  const t = S.profile.targets, d = S.data, tot = d.totals, td = today(), b = d.budget;
  const cs = calState(tot.kcal, b.total), room = b.total - Math.round(tot.kcal);
  const mst = MACROS.map(([k]) => nutState(k, macroEaten(k, tot), t[k], room));
  const ws = S.weekOf, canNext = addDays(ws, 7) <= td;
  const days = [...Array(7)].map((_, i) => addDays(ws, i));
  const label = `${dparse(ws).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })} – ${dparse(days[6]).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}`;
  const st = d.steps;
  el.innerHTML = `
    <header class="top"><div class="brand"><img src="/static/icons/icon-192.png" alt="">Forkcast</div>
      <div style="display:flex;gap:8px;align-items:center"><button class="pill" data-act="tab" data-tab="progress" aria-label="Streak">${icon('flame')}${d.streak.current}</button>
        <button data-act="tab" data-tab="settings" aria-label="${esc(S.profile.name)}">${avatar(S.profile)}</button></div></header>
    <div class="weeknav"><button data-act="week" data-d="-7" aria-label="Previous week">${icon('left')}</button>
      <span>${S.day === td ? 'Today' : niceDay(S.day)} · ${label}</span>
      <button data-act="week" data-d="7" ${canNext ? '' : 'disabled'} aria-label="Next week">${icon('right')}</button></div>
    <div class="week" id="week">${days.map(x => {
      const r = S.range[x], fut = x > td;
      return `<button class="wd ${x === S.day ? 'sel' : ''} ${fut ? 'future' : ''} ${x === td ? 'today' : ''}" data-act="day" data-day="${x}" ${fut ? 'disabled' : ''}>
        ${'SMTWTFS'[dparse(x).getDay()]}<div class="ring">${r ? calRing(36, 4, r.kcal, t.kcal) : ring(36, 4, 0, 'var(--accent)', 'stroke-dasharray="3 4"')}<span>${dparse(x).getDate()}</span></div></button>`;
    }).join('')}</div>

    <div class="pager" id="pager">
      <div class="pg">
        ${heroCard(tot.kcal, b.total, b.total !== b.base ? 'budget' : 'goal',
          b.added_burned || b.rollover ? `<div class="adds">${b.added_burned ? `<span class="tag good">+${fmt(b.added_burned)} burned</span>` : ''}${b.rollover ? `<span class="tag good">+${fmt(b.rollover)} rollover</span>` : ''}</div>` : '')}
        <div class="macros">${MACROS.map(([k, l, c], i) => targetCard(macroLabel(k, l), c, macroEaten(k, tot), t[k], mst[i])).join('')}</div>
        ${roomNote(cs, mst)}
      </div>
      <div class="pg">
        <div class="macros" style="margin-top:0">${EXTRAS.map(([k, l, c, u]) => targetCard(l, c, tot[k] || 0, t[k], nutState(k, tot[k] || 0, t[k], null, u))).join('')}</div>
        <div class="act2">
          <button class="card tile" data-act="steps"><div class="ti">${ring(48, 5, st.steps / Math.max(1, st.goal), 'var(--good)')}${icon('shoe')}</div>
            <div><b>${fmt(st.steps)}</b><small>steps</small>${st.stale ? '<small style="color:var(--warn);font-weight:700">sync stopped</small>' : st.steps || st.synced ? `<small>≈ ${fmt(st.kcal)} kcal</small>` : '<small>tap to add</small>'}</div></button>
          <button class="card tile" data-act="exercise"><div class="ti" style="background:color-mix(in srgb, var(--accent) 14%, transparent);border-radius:50%;color:var(--accent)">${icon('dumbbell')}</div>
            <div><b>${fmt(b.exercise)}</b><small>kcal exercise</small><small>${d.exercises.length ? d.exercises.length + (d.exercises.length > 1 ? ' sessions' : ' session') : 'tap to add'}</small></div></button>
        </div>
        ${st.synced && !st.stale ? `<p class="note syncnote">${icon('shoe')}${syncLine(st)}</p>` : ''}
        ${st.stale ? `<button class="callout" data-act="${st.synced.source === 'apple_health' ? 'appleHealth' : 'steps'}" style="display:block;width:100%;text-align:left;margin:10px 0 0">
          <b>Steps sync stopped</b> – ${st.synced.source === 'apple_health' ? 'check Tailscale on your iPhone' : 'open the app on your phone to sync'}. Last synced ${niceSync(st.synced.ts)}.</button>` : ''}
        <button class="card water" data-act="nutrients" style="width:100%;text-align:left"><div class="wi" style="background:color-mix(in srgb, var(--good) 15%, transparent);color:var(--good)">${icon('heart')}</div>
          <div class="wt"><b>Vitamins & minerals</b><div>${d.micro.ok + d.micro.low + d.micro.over ? `${d.micro.ok} on track · ${d.micro.low} low${d.micro.over ? ' · ' + d.micro.over + ' over' : ''}${d.micro.unknown ? ' · ' + d.micro.unknown + ' unknown' : ''}` : 'Nothing to show yet'}</div></div>
          <span style="color:var(--faint)">${icon('right')}</span></button>
        <div class="card water"><div class="wi">${icon('drop')}</div>
          <div class="wt"><b>${r1(d.water_ml / CUP)} <span class="muted" style="font-weight:600">/ ${Math.round((S.profile.water_goal_ml || 2000) / CUP)} cups</span></b><div>Water · ${fmt(d.water_ml)} ml</div></div>
          <button class="rbtn" data-act="water" data-d="-1" aria-label="Less water">−</button>
          <button class="rbtn" data-act="water" data-d="1" aria-label="More water">+</button></div>
      </div>
    </div>
    <div class="dots" id="dots"><i></i><i></i></div>

    ${d.cheers.filter(c => c.kind === 'day').length ? `<div class="chz" style="margin:12px 2px 0">${d.cheers.filter(c => c.kind === 'day').map(c => `<span>${EMO[c.emoji] || ''} ${esc(c.from_name)} cheered your day${c.note ? ': ' + esc(c.note) : ''}</span>`).join('')}</div>` : ''}
    <div class="section" style="margin-top:14px"><h3>${S.day === td ? "Today's meals" : 'Meals · ' + niceDay(S.day)}</h3><span class="link">${d.meals.length ? d.meals.length + ' logged' : ''}</span></div>
    <div id="meals">${d.meals.length ? d.meals.map(mealCard).join('') :
      `<div class="card empty"><b>Nothing logged ${S.day === td ? 'yet' : 'this day'}</b>Tap the + button to snap a photo, describe a meal or scan a barcode.</div>`}</div>
    ${d.exercises.length ? `<div class="section"><h3>Exercise</h3><span class="link">${fmt(b.exercise)} kcal</span></div>${d.exercises.map(exRow).join('')}` : ''}`;

  // swipe the week strip to change weeks
  let x0 = null;
  const wk = $('#week', el);
  wk.addEventListener('touchstart', e => { x0 = e.touches[0].clientX; }, { passive: true });
  wk.addEventListener('touchend', e => {
    if (x0 === null) return;
    const dx = e.changedTouches[0].clientX - x0; x0 = null;
    if (Math.abs(dx) > 60) ACT.week({ dataset: { d: dx < 0 ? 7 : -7 } });
  });
  // the two-page card strip: remember the page across redraws
  const pager = $('#pager', el), dots = $$('#dots i', el);
  const mark = () => dots.forEach((x, i) => x.classList.toggle('on', i === S.page));
  // The strip is only as tall as the page that is showing, so a taller second page leaves no blank space under the first.
  const pages = $$('.pg', pager);
  const fit = () => { const pg = pages[S.page] || pages[0]; if (pg && pg.offsetHeight) pager.style.height = pg.offsetHeight + 4 + 'px'; };
  if (S.page) pager.scrollLeft = S.page * pager.clientWidth;
  mark(); fit();
  pager.addEventListener('scroll', () => { const p = Math.round(pager.scrollLeft / Math.max(1, pager.clientWidth)); if (p !== S.page) { S.page = p; mark(); fit(); } }, { passive: true });
  if (window.ResizeObserver) { const watch = new ResizeObserver(fit); pages.forEach(pg => watch.observe(pg)); }
}

const SRC_ICON = { photo: 'camera', text: 'pencil', barcode: 'barcode', manual: 'fork', search: 'search', label: 'tag', custom: 'bookmark' };
function mealThumb(m) {
  return m.photo ? `<img class="thumb" loading="lazy" src="/photos/${m.photo.replace('.jpg', '_t.jpg')}" alt="">` : `<div class="thumb">${icon(SRC_ICON[m.source] || 'fork')}</div>`;
}
function mealCard(m) {
  const ch = ((S.data && S.data.cheers) || []).filter(c => c.kind === 'meal' && c.meal_id === m.id);
  return `<button class="card meal" data-act="meal" data-id="${m.id}">${mealThumb(m)}
    <div class="info"><div class="row"><div class="nm">${esc(m.name)}</div><div class="tm">${niceTime(m.ts)}</div></div>
      ${m.shared_by || ch.length ? `<div class="chz" style="margin:3px 0 0">${m.shared_by ? `<span class="by">${esc(m.shared_by.startsWith('from ') ? m.shared_by : 'by ' + m.shared_by)}</span>` : ''}${ch.map(c => `<span title="${esc(c.note || '')}">${EMO[c.emoji] || ''} ${esc(c.from_name)}</span>`).join('')}</div>` : ''}
      <div class="kc">${icon('flame')}${fmt(m.kcal)} <span class="muted small" style="font-weight:600">kcal</span></div>
      <div class="chips">${MACROS.map(([k, l, c]) => `<span><i class="dot" style="background:${c}"></i>${fmt(m[k])}g</span>`).join('')}</div></div></button>`;
}
function exRow(x) {
  return `<button class="card exrow" data-act="exercise"><div class="ei">${icon('dumbbell')}</div>
    <div class="l"><b>${esc(x.name)}</b><small>${x.minutes ? fmt(x.minutes) + ' min' : 'entered by hand'}${x.intensity ? ' · ' + x.intensity : ''} · ${niceTime(x.ts)}</small></div>
    <div class="k">${fmt(x.kcal)} kcal</div></button>`;
}

ACT.day = async b => { await loadDay(b.dataset.day); render(); };
ACT.week = async b => {
  const td = today();
  let nd = addDays(S.day, Number(b.dataset.d));
  if (nd > td) { if (weekStart(nd) > td) return; nd = td; }
  await loadDay(nd); render();
};
ACT.water = async b => {
  const ml = Math.max(0, S.data.water_ml + Number(b.dataset.d) * CUP);
  S.data.water_ml = ml; render();
  await POST('/api/water', { day: S.day, ml });
};
ACT.meal = b => {
  const m = S.data.meals.find(x => x.id === Number(b.dataset.id));
  if (m) openEditor(JSON.parse(JSON.stringify(m)));
};

/* ---------- the + menu ---------- */
ACT.add = () => {
  if (S.tab === 'plsi') {
    const f = $('#plsiFrame');
    if (f) f.src = plsiUrl('data');
    return;
  }
  openSheet(`<h2>Log${S.day === today() ? '' : ' · ' + esc(niceDay(S.day))}</h2>
    <div class="addgrid">
      <button class="primary" data-act="goCamera"><span class="ai">${icon('camera')}</span><span>Scan a meal<small>Take or upload a photo</small></span></button>
      <button data-act="goText"><span class="ai">${icon('pencil')}</span><span>Describe it<small>"2 eggs and toast"</small></span></button>
      <button data-act="goSearch"><span class="ai">${icon('search')}</span><span>Search food<small>USDA, brands, chains</small></span></button>
      <button data-act="goBarcode"><span class="ai">${icon('barcode')}</span><span>Barcode<small>Packaged food</small></span></button>
      <button data-act="goLabel"><span class="ai">${icon('tag')}</span><span>Nutrition label<small>Photograph the panel</small></span></button>
      <button data-act="goSaved"><span class="ai">${icon('bookmark')}</span><span>Saved & recent<small>Log it again</small></span></button>
      <button data-act="goExercise"><span class="ai">${icon('dumbbell')}</span><span>Exercise<small>Run, weights, walk…</small></span></button>
      <button data-act="goLabs"><span class="ai">${icon('spark')}</span><span>Upload blood work<small>Quest / Labcorp PDF or CSV</small></span></button>
    </div>`, { panel: true });
};
ACT.goLabs = () => swap(() => { S.tab = 'plsi'; S.plsiHash = 'data'; render(); });
const swap = async fn => { await closeSheet(); setTimeout(fn, 40); };   // close the menu, then open the next screen
ACT.goCamera = () => swap(() => openCamera('food'));
ACT.goBarcode = () => swap(() => openCamera('barcode'));
ACT.goLabel = () => swap(() => openCamera('label'));
ACT.goText = () => swap(openTextLog);
ACT.goSearch = () => swap(() => openSearch({ title: 'Search food', allowCustom: true,
  onPick: f => openEditor(newMeal(f.custom ? 'custom' : 'search', [f.custom ? itemFromCustom(f) : itemFromFood(f)], f.custom ? f.name : shortName(f.description).split(',')[0])) }));
ACT.goSaved = () => swap(openSaved);
ACT.goExercise = () => swap(openExercise);

function newMeal(source, items, name = '') {
  // meals logged for a past day get that day at the current clock time
  return { id: null, day: S.day, ts: stampFor(S.day), name: cap(name), source, photo: null, servings: 1, items, health: null, saved: false };
}
function stampFor(day) {
  const now = new Date(), d = dparse(day);
  d.setHours(now.getHours(), now.getMinutes(), 0, 0);
  return d.getTime();
}

/* ---------- saved meals, my foods, recent: tap to review, or + to log straight away ---------- */
async function openSaved() {
  const el = openSheet(`${sheetHead('Saved & recent')}<div class="body" id="sv"><p class="muted" style="text-align:center;padding:30px">Loading…</p></div>`);
  const [sv, rc, cf] = await Promise.all([GET('/api/saved'), GET('/api/recent'), GET('/api/custom-foods')]);
  const chips = m => `<div class="chips">${MACROS.map(([k, l, c]) => `<span><i class="dot" style="background:${c}"></i>${fmt(m[k])}g</span>`).join('')}</div>`;
  const row = m => `<div class="card meal" style="padding-right:8px"><button data-open="${m.id}" style="display:flex;gap:14px;align-items:center;flex:1;min-width:0;text-align:left">${mealThumb(m)}
    <div class="info"><div class="nm">${esc(m.name)}</div><div class="kc">${icon('flame')}${fmt(m.kcal)} <span class="muted small" style="font-weight:600">kcal</span></div>${chips(m)}</div></button>
    <button class="quick" data-relog="${m.id}" aria-label="Log again">${icon('plus')}</button></div>`;
  const frow = f => `<div class="card meal" style="padding-right:8px"><button data-fopen="${f.id}" style="display:flex;gap:14px;align-items:center;flex:1;min-width:0;text-align:left">
    ${f.photo ? `<img class="thumb" src="/photos/${f.photo.replace('.jpg', '_t.jpg')}" alt="">` : `<div class="thumb">${icon('tag')}</div>`}
    <div class="info"><div class="nm">${esc(f.name)}</div><div class="kc">${icon('flame')}${fmt(f.kcal)} <span class="muted small" style="font-weight:600">kcal · ${esc(f.serving_label || 'serving')}</span></div>${chips(f)}</div></button>
    <button class="quick" data-flog="${f.id}" aria-label="Log it">${icon('plus')}</button></div>`;
  const all = [...sv.meals, ...rc.meals], box = $('#sv', el);
  box.innerHTML = all.length || cf.foods.length ? `
    <p class="note" style="padding:0 4px 4px">Tap a row to check it first, or + to log it straight away${S.day === today() ? '' : ' on ' + esc(niceDay(S.day))}.</p>
    ${sv.meals.length ? `<div class="section" style="margin-top:10px"><h3>Saved meals</h3></div>${sv.meals.map(row).join('')}` : ''}
    ${cf.foods.length ? `<div class="section"><h3>My foods</h3><span class="link">from labels</span></div>${cf.foods.map(frow).join('')}` : ''}
    ${rc.meals.length ? `<div class="section"><h3>Recent</h3></div>${rc.meals.map(row).join('')}` : ''}`
    : `<div class="card empty" style="margin-top:20px"><b>Nothing here yet</b>Meals you log show up here. Tap the bookmark on a meal to keep it at the top.</div>`;
  box.onclick = async e => {
    const q = sel => e.target.closest(sel);
    let b;
    if ((b = q('[data-relog]'))) {
      const m = await POST(`/api/meals/${b.dataset.relog}/relog`, { day: S.day, ts: stampFor(S.day) });
      mirrorMeal(m);
      await closeAllSheets(); S.tab = 'home'; await refresh(); toast(`Logged ${m.name} · ${fmt(m.kcal)} kcal`);
    } else if ((b = q('[data-open]'))) {
      const m = all.find(x => x.id === Number(b.dataset.open));
      const copy = newMeal(m.source, JSON.parse(JSON.stringify(m.items)), m.name);
      copy.photo = m.photo; copy.servings = m.servings; copy.health = m.health;
      openEditor(copy, { relog: true });
    } else if ((b = q('[data-flog]')) || (b = q('[data-fopen]'))) {
      const f = cf.foods.find(x => x.id === Number(b.dataset.flog || b.dataset.fopen));
      const meal = newMeal('custom', [itemFromCustom(f)], f.name);
      meal.photo = f.photo;
      if (b.dataset.fopen) return openEditor(meal);
      const m = await POST('/api/meals', meal);
      mirrorMeal(m);
      await closeAllSheets(); S.tab = 'home'; await refresh(); toast(`Logged ${m.name} · ${fmt(m.kcal)} kcal`);
    }
  };
}

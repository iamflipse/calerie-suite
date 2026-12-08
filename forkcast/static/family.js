/* Family: what others chose to share (today's cards, a person's day, a leaderboard), cheers, copying a
   meal, and my own sharing switches. The server decides what is visible; this only draws what it sends. */
'use strict';
const FA = { data: null, person: null, day: null };
const EMO = { thumb: '👍', heart: '❤️', fire: '🔥' };
const SHARES = [
  ['calories', 'Calories and macros vs goal', 'How much you have eaten against your budget'],
  ['activity', 'Steps and exercise', 'Step count and workouts'],
  ['streak', 'Streak', 'How many days in a row you have logged'],
  ['meals', 'Meals and photos', 'What you ate, with the photos. Others can cheer a meal or log it too'],
  ['micros', 'Vitamins and minerals', "Today's totals against your targets"],
  ['weight', 'Weight and progress photos', 'Your weight log and body photos'],
];

async function renderFamily(el) {
  el.innerHTML = `<header class="top"><h2 class="title">Family</h2></header><p class="muted" style="padding:30px;text-align:center">Loading…</p>`;
  FA.data = await GET('/api/family?date=' + today());
  if (S.tab !== 'family') return;
  const d = FA.data, others = d.people;
  const card = p => {
    const c = p.calories, a = p.activity, m = p.last_meal, cs = c ? calState(c.eaten, c.budget) : null;
    const nothing = !c && !a && p.streak == null && !m;
    return `<button class="card fam" data-act="famOpen" data-id="${p.id}" ${!p.onboarded || nothing ? 'disabled' : ''}>
      <div class="fh">${avatar(p, 'lg')}<div><b>${esc(p.name)}${c && c.diet_label ? `<span class="dtag">${esc(c.diet_label)}</span>` : ''}</b><small>${!p.onboarded ? 'Has not finished setting up' : nothing ? 'Not sharing anything' : c ? `${fmt(c.eaten)} of ${fmt(c.budget)} kcal` : 'Calories not shared'}</small>${cs && cs.left <= 0 ? `<small style="color:${cs.tone === 'neutral' ? 'var(--muted)' : TONE[cs.tone]};font-weight:700">${cs.short}</small>` : ''}</div>
        ${p.streak != null ? `<span class="pill" style="height:32px;box-shadow:none;background:var(--card2)">${icon('flame')}${p.streak}</span>` : ''}${p.onboarded && !nothing ? icon('right') : ''}</div>
      ${c ? `<div style="margin-top:12px">${meter(c.eaten, c.budget, 'var(--accent)', cs)}</div>` : ''}
      ${a || m ? `<div class="fm">${a ? `<span>${icon('shoe')}${fmt(a.steps)} steps</span>${a.sessions ? `<span>${icon('dumbbell')}${fmt(a.exercise_kcal)} kcal</span>` : ''}` : ''}
        ${m ? `<span class="lm">${m.photo ? `<img src="/family/photo/${p.id}/${m.photo.replace('.jpg', '_t.jpg')}" alt="">` : icon('fork')}${esc(m.name)} · ${fmt(m.kcal)} kcal</span>` : ''}</div>` : ''}
    </button>`;
  };
  const board = (title, rows, unit, sub) => rows.length ? `<div class="card" style="margin-bottom:10px"><div class="chead" style="margin-bottom:6px"><div><div class="l">${sub}</div><b style="font-size:17px">${title}</b></div></div>
    ${rows.map((r, i) => `<div class="lb ${r.me ? 'me' : ''}"><span class="rk">${i + 1}</span>${avatar(r)}<span class="nm">${esc(r.name)}${r.me ? ' (you)' : ''}</span>
      <div class="bar"><i style="width:${rows[0].value ? r.value / rows[0].value * 100 : 0}%;background:${esc(r.color)}"></i></div><b>${fmt(r.value)}${unit}</b></div>`).join('')}</div>` : '';
  el.innerHTML = `<header class="top"><h2 class="title">Family</h2><button class="btn sm soft" data-act="famShare">${icon('share')}Sharing</button></header>
    ${d.inbox.length ? `<div class="section" style="margin-top:6px"><h3>Cheers for you</h3><span class="link">${d.unseen ? d.unseen + ' new' : ''}</span></div>
      <div class="card list">${d.inbox.slice(0, 5).map(c => `<div class="li" style="min-height:52px"><span style="font-size:22px">${EMO[c.emoji] || ''}</span>
        <span class="k">${esc(c.from_name)} cheered your ${c.kind === 'meal' ? esc(c.meal || 'meal') : 'day'}<small>${c.note ? '“' + esc(c.note) + '” · ' : ''}${esc(niceDay(c.day))}</small></span>${c.seen ? '' : '<i class="badge" style="position:static"></i>'}</div>`).join('')}</div>` : ''}
    <div class="section"><h3>Today</h3><span class="link">${others.length ? 'what each person shares' : ''}</span></div>
    ${others.length ? others.map(card).join('') : `<div class="card empty"><b>Just you so far</b>Family members add themselves from the “Who's using this?” screen (Settings → Switch person → Add person) on their own phone.</div>`}
    ${others.length ? `<div class="section"><h3>This week</h3><span class="link">last 7 days</span></div>
      ${board('Steps', d.leaderboard.steps, '', 'Total for the week')}${board('Days on target', d.leaderboard.on_target, '', 'Calories within 85–105% of budget')}
      <p class="note">The boards include you and everyone who shares that item.</p>` : ''}`;
  if (d.unseen) { POST('/api/cheers/seen').catch(() => {}); if (S.data) S.data.cheers_unseen = 0; $$('.tabs .badge').forEach(b => b.remove()); }
}

/* ---------- one person's shared day (read-only) ---------- */
ACT.famOpen = b => openPerson(Number(b.dataset.id), today());
async function openPerson(id, day) {
  FA.day = day;
  const el = FA.el = openSheet(`<div class="head"><button class="iconbtn" data-act="close" aria-label="Back">${icon('left')}</button><h2 id="fptitle"></h2><span style="width:44px"></span></div>
    <div class="weeknav" style="margin:0 14px 4px"><button id="fpprev" aria-label="Day before">${icon('left')}</button><span id="fpday"></span><button id="fpnext" aria-label="Day after">${icon('right')}</button></div>
    <div class="body" id="fpbody"></div>`);
  const load = async () => {
    FA.person = await GET(`/api/family/${id}/day?date=${FA.day}`);
    if (stack.some(s => s.el === el)) drawPerson();
  };
  FA.reload = load;
  $('#fpprev', el).onclick = () => { FA.day = addDays(FA.day, -1); load(); };
  $('#fpnext', el).onclick = () => { if (FA.day < today()) { FA.day = addDays(FA.day, 1); load(); } };
  el.addEventListener('click', personClick);
  await load();
}
function drawPerson() {
  const p = FA.person, el = FA.el, sh = p.shares, c = p.calories, a = p.activity, mine = S.profile.id;
  $('#fptitle', el).innerHTML = `${avatar(p)} ${esc(p.name)}${p.calories && p.calories.diet_label ? `<span class="dtag">${esc(p.calories.diet_label)}</span>` : ''}`;
  $('#fpday', el).textContent = niceDay(FA.day);
  $('#fpnext', el).disabled = FA.day >= today();
  const chips = list => list.length ? `<div class="chz">${list.map(x => `<span class="${x.from_pid === mine ? 'mine' : ''}">${EMO[x.emoji] || ''} ${esc(x.from_pid === mine ? 'You' : x.from_name)}${x.note ? ': ' + esc(x.note) : ''}</span>`).join('')}</div>` : '';
  const cheers = p.cheers || [], dayCh = cheers.filter(x => x.kind === 'day');
  const hidden = SHARES.filter(([k]) => !sh[k]).map(([, l]) => l.toLowerCase());
  const lb = S.profile.units.weight !== 'kg', w = kg => (lb ? Math.round(kg * LB * 10) / 10 + ' lb' : Math.round(kg * 10) / 10 + ' kg');
  $('#fpbody', el).innerHTML = `
    ${c ? `${heroCard(c.eaten, c.budget, 'budget')}
      <div class="macros">${MACROS.map(([k, l, col]) => { const m = c.macros[k]; return targetCard(macroLabel(k, l, c), col, m.eaten, m.target, nutState(k, m.eaten, m.target, c.budget - Math.round(c.eaten), 'g', c)); }).join('')}</div>` : ''}
    ${a || p.streak != null ? `<div class="act2">${a ? `<div class="card tile"><div class="ti">${ring(48, 5, a.steps / Math.max(1, a.goal), 'var(--good)')}${icon('shoe')}</div><div><b>${fmt(a.steps)}</b><small>steps</small><small>goal ${fmt(a.goal)}</small></div></div>` : ''}
      ${a ? `<div class="card tile"><div class="ti" style="background:color-mix(in srgb, var(--accent) 14%, transparent);border-radius:50%;color:var(--accent)">${icon('dumbbell')}</div><div><b>${fmt(a.exercise_kcal)}</b><small>kcal exercise</small><small>${a.sessions} session${a.sessions === 1 ? '' : 's'}</small></div></div>` : ''}
      ${p.streak != null && !a ? `<div class="card tile"><div class="ti" style="color:var(--accent)">${icon('flame')}</div><div><b>${p.streak}</b><small>day streak</small></div></div>` : ''}</div>` : ''}
    ${p.streak != null && a ? `<p class="note" style="padding:8px 4px 0">${icon('flame', 'inl')} ${p.streak}-day logging streak</p>` : ''}
    ${c || a || p.streak != null ? `<div class="rowbtns"><button class="btn soft" data-fa="cheerday">${dayCh.some(x => x.from_pid === mine) ? 'Change your cheer' : `Cheer ${esc(p.name)}'s day`}</button></div>${chips(dayCh)}` : ''}
    ${p.meals ? `<div class="section"><h3>Meals</h3><span class="link">${p.meals.length ? p.meals.length + ' logged' : ''}</span></div>
      ${p.meals.length ? p.meals.map(m => `<div class="card" style="padding:10px;margin-bottom:10px"><div class="meal" style="padding:0;margin:0;box-shadow:none;background:none">
          ${m.photo ? `<img class="thumb" loading="lazy" src="/family/photo/${p.id}/${m.photo.replace('.jpg', '_t.jpg')}" alt="">` : `<div class="thumb">${icon('fork')}</div>`}
          <div class="info"><div class="row"><div class="nm">${esc(m.name)}</div><div class="tm">${niceTime(m.ts)}</div></div>
            <div class="kc">${icon('flame')}${fmt(m.kcal)} <span class="muted small" style="font-weight:600">kcal</span></div>
            <div class="chips">${MACROS.map(([k, l, col]) => `<span><i class="dot" style="background:${col}"></i>${fmt(m[k])}g</span>`).join('')}</div></div></div>
        <p class="note" style="padding:8px 4px 0">${m.items.map(i => esc(cap(i.name))).join(' · ')}</p>
        ${chips(cheers.filter(x => x.kind === 'meal' && x.meal_id === m.id))}
        <div class="rowbtns" style="margin-bottom:0"><button class="btn soft" data-fa="cheermeal" data-id="${m.id}">${cheers.some(x => x.kind === 'meal' && x.meal_id === m.id && x.from_pid === mine) ? 'Change cheer' : 'Cheer'}</button>
          <button class="btn soft" data-fa="copy" data-id="${m.id}">${icon('copy')}Log this too</button></div></div>`).join('')
        : `<div class="card empty"><b>No meals logged</b>${esc(p.name)} has not logged anything ${FA.day === today() ? 'yet today' : 'this day'}.</div>`}` : ''}
    ${p.micros ? `<div class="section"><h3>Vitamins and minerals</h3></div><div class="card" style="padding:4px 16px">${p.micros.map(n => `<div class="mrow"><span>${esc(n.label)}</span>
        <span class="a">${n.total == null ? '<em>unknown</em>' : mfmt(n.total, n.unit) + ' ' + n.unit}</span><span class="p" style="color:${microColor(n)}">${n.pct == null ? '' : Math.round(n.pct * 100) + '%'}</span></div>`).join('')}</div>` : ''}
    ${p.weight ? `<div class="section"><h3>Weight</h3></div><div class="card"><div class="chead" style="margin-bottom:0"><div><div class="l">Current</div><div class="v">${p.weight.current ? w(p.weight.current) : '–'}</div></div>
        ${p.weight.start && p.weight.current ? `<div style="text-align:right"><div class="l">Since the start</div><div class="v" style="font-size:22px">${(p.weight.current - p.weight.start > 0 ? '+' : '') + w(p.weight.current - p.weight.start)}</div></div>` : ''}</div></div>
      ${p.weight.photos.length ? `<div class="bgrid" style="margin-top:10px">${p.weight.photos.slice(0, 6).map(b => `<div class="bph"><img loading="lazy" src="/family/body/${p.id}/${b.photo.replace('.jpg', '_t.jpg')}" alt=""><span>${esc(shortDay(b.day))}${b.weight_kg ? '<br>' + w(b.weight_kg) : ''}</span></div>`).join('')}</div>` : ''}` : ''}
    <p class="note" style="text-align:center;padding-top:18px">${!p.onboarded ? esc(p.name) + ' has not finished setting up.' : hidden.length ? `${esc(p.name)} keeps private: ${hidden.join(', ')}.` : `${esc(p.name)} shares everything.`} You can look, but not change anything.</p>`;
}
async function personClick(e) {
  const b = e.target.closest('[data-fa]'); if (!b) return;
  const p = FA.person, a = b.dataset.fa;
  if (a === 'cheerday') cheerPanel(p, { kind: 'day', day: FA.day }, `${p.name}'s day`);
  else if (a === 'cheermeal') { const m = p.meals.find(x => x.id === Number(b.dataset.id)); cheerPanel(p, { kind: 'meal', meal_id: m.id }, m.name); }
  else if (a === 'copy') copyPanel(p, p.meals.find(x => x.id === Number(b.dataset.id)));
}
function cheerPanel(p, target, label) {
  const mine = (p.cheers || []).find(x => x.from_pid === S.profile.id && x.kind === target.kind && (target.kind === 'day' || x.meal_id === target.meal_id));
  let emoji = mine ? mine.emoji : 'thumb';
  const el = openSheet(`<h2>Cheer ${esc(label)}</h2>
    <div class="emo">${Object.entries(EMO).map(([k, v]) => `<button data-e="${k}" class="${k === emoji ? 'on' : ''}">${v}</button>`).join('')}</div>
    <label class="field"><span>Add a note (optional)</span><input class="inp" id="chnote" maxlength="80" placeholder="Looks great!" value="${esc(mine ? mine.note || '' : '')}"></label>
    <button class="btn" id="chgo">Send to ${esc(p.name)}</button>
    ${mine ? `<button class="btn ghost" id="chdel" style="margin-top:10px">Take it back</button>` : ''}`, { panel: true });
  $('.emo', el).onclick = e => { const b = e.target.closest('[data-e]'); if (!b) return; emoji = b.dataset.e; $$('.emo button', el).forEach(x => x.classList.toggle('on', x === b)); };
  const send = async em => {
    try { await POST(`/api/family/${p.id}/cheer`, { ...target, emoji: em, note: em ? $('#chnote', el).value : '' }); await closeSheet(); toast(em ? `Sent to ${p.name}` : 'Taken back'); await FA.reload(); }
    catch (err) { toast(err.message); }
  };
  $('#chgo', el).onclick = () => send(emoji);
  if ($('#chdel', el)) $('#chdel', el).onclick = () => send('');
}
function copyPanel(p, m) {
  let servings = 1;
  const el = openSheet(`<h2>Log this too</h2>
    <p class="muted" style="margin:0 4px 14px">${esc(m.name)} from ${esc(p.name)}, added to ${S.day === today() ? 'your day today' : 'your ' + esc(niceDay(S.day))}.</p>
    <div class="card servrow" style="margin-bottom:14px"><span>Your servings<small class="muted" style="display:block;font-weight:600;font-size:12.5px" id="cpk"></small></span><div class="stepper">
      <button class="rbtn" id="cpm">−</button><b id="cps">1</b><button class="rbtn" id="cpp">+</button></div></div>
    <button class="btn" id="cpgo">Log it for me</button>`, { panel: true });
  const per = m.kcal / (m.servings || 1);
  const upd = () => { $('#cps', el).textContent = r1(servings); $('#cpk', el).textContent = `${fmt(per * servings)} kcal (${esc(p.name)} had ${r1(m.servings || 1)})`; };
  $('#cpm', el).onclick = () => { servings = clamp(servings - 0.5, 0.5, 20); upd(); };
  $('#cpp', el).onclick = () => { servings = clamp(servings + 0.5, 0.5, 20); upd(); };
  upd();
  $('#cpgo', el).onclick = async () => {
    try {
      const mine = await POST(`/api/family/${p.id}/meals/${m.id}/copy`, { day: S.day, ts: stampFor(S.day), servings });
      mirrorMeal(mine);
      await closeSheet(); toast(`Logged for you · ${fmt(mine.kcal)} kcal`);
      await loadDay(S.day);
    } catch (err) { toast(err.message); }
  };
}

/* ---------- what I share ---------- */
ACT.famShare = () => {
  const el = openSheet(`${sheetHead('Family sharing')}<div class="body" id="shbody"></div>`, { onClose: () => { if (S.tab === 'family' || S.tab === 'settings') render(); } });
  const draw = () => {
    const sh = S.profile.share, isApp = !!native();
    $('#shbody', el).innerHTML = `<p class="note" style="padding:0 4px 12px">Choose what the rest of the family can see about you. Anything switched off is not sent to anyone. Nobody can change your data either way.</p>
      <div class="card list">${SHARES.map(([k, l, d]) => `<button class="li" data-sh="${k}"><span class="k">${l}<small>${d}</small></span><i class="sw ${sh[k] ? 'on' : ''}"></i></button>`).join('')}</div>
      <div class="section"><h3>Also</h3></div>
      <div class="card list">
        <button class="li" data-opt="allow_family_meals"><span class="k">Let family log shared meals for me<small>When someone logs a family dinner they can add your portion to your day</small></span><i class="sw ${S.profile.allow_family_meals ? 'on' : ''}"></i></button>
        <button class="li" data-opt="notify_cheers"><span class="k">Notify me when someone cheers<small>${isApp ? 'A phone notification, within about half an hour' : 'Android app only. Here you get a dot on the Family tab'}</small></span><i class="sw ${S.profile.notify_cheers ? 'on' : ''}"></i></button>
      </div>
      <p class="note">New cheers always show as a dot on the Family tab.</p>`;
  };
  el.addEventListener('click', async e => {
    const a = e.target.closest('[data-sh]'), o = e.target.closest('[data-opt]');
    if (!a && !o) return;
    try {
      const patch = a ? { share: { ...S.profile.share, [a.dataset.sh]: !S.profile.share[a.dataset.sh] } } : { [o.dataset.opt]: !S.profile[o.dataset.opt] };
      S.profile = await PUT('/api/profile', { ...patch, targets: S.profile.targets });
      if (o && o.dataset.opt === 'notify_cheers' && S.profile.notify_cheers) nativeCall('askNotifications');
      draw();
    } catch (err) { toast(err.message); }
  });
  draw();
};

/* Exercise logging (quick types, "describe it", manual kcal) and steps. */
'use strict';
const EX = { types: null, tab: 'quick', kind: 'run', intensity: 'moderate', minutes: 30, parsed: null };

async function openExercise() {
  if (!EX.types) EX.types = (await GET('/api/exercise/types')).types;
  EX.parsed = null;
  const el = openSheet(`${sheetHead('Exercise' + (S.day === today() ? '' : ' · ' + niceDay(S.day)))}<div class="body" id="exbody"></div>`,
    { onClose: () => { if (S.tab === 'home') refresh(); } });
  const draw = () => {
    const list = S.data.exercises, w = S.profile.weight_kg;
    const t = EX.types.find(x => x.key === EX.kind) || EX.types[0];
    const met = t.mets[['light', 'moderate', 'hard'].indexOf(EX.intensity)];
    const kcal = Math.round(met * w * EX.minutes / 60);
    let form;
    if (EX.tab === 'quick') {
      form = `<div class="types">${EX.types.map(x => `<button class="${x.key === EX.kind ? 'on' : ''}" data-kind="${x.key}">${x.label}</button>`).join('')}</div>
        <div class="field"><span>How hard</span><div class="seg" id="exint">${['light', 'moderate', 'hard'].map(i => `<button class="${EX.intensity === i ? 'on' : ''}" data-i="${i}">${cap(i)}</button>`).join('')}</div></div>
        <div class="field"><span>How long (minutes)</span><div style="display:flex;gap:8px;align-items:center">
          <button class="rbtn" data-min="-5">−</button><input class="inp" id="exmin" type="number" inputmode="numeric" value="${EX.minutes}" style="text-align:center;flex:1">
          <button class="rbtn" data-min="5">+</button></div>
          <div class="portions" style="margin:10px 0 0;padding:0">${[15, 30, 45, 60, 90].map(m => `<button data-setmin="${m}">${m} min</button>`).join('')}</div></div>
        <div class="bigkcal"><b id="exk">${fmt(kcal)}</b><span>kcal</span>
          <small id="exf">${met} MET × ${r1(w)} kg × ${r1(EX.minutes / 60)} h</small></div>
        <button class="btn" id="exadd">Add ${esc(t.label.toLowerCase())}</button>`;
    } else if (EX.tab === 'text') {
      form = EX.parsed ? `<p class="note" style="padding:0 4px 10px">Here is what I understood. Tap Add to log ${EX.parsed.length > 1 ? 'them' : 'it'}.</p>
        ${EX.parsed.map(a => `<div class="card exrow"><div class="ei">${icon('dumbbell')}</div><div class="l"><b>${esc(a.name)}</b>
          <small>${fmt(a.minutes)} min · ${a.intensity} · ${a.met} MET</small></div><div class="k">${fmt(a.kcal)} kcal</div></div>`).join('')}
        <button class="btn" id="exaddall" style="margin-top:8px">Add · ${fmt(EX.parsed.reduce((s, a) => s + a.kcal, 0))} kcal</button>
        <button class="btn ghost" id="exagain" style="margin-top:10px">Describe it differently</button>`
        : `<textarea class="inp" id="extx" placeholder="Ran 5k in 28 minutes, then 20 minutes of weights" maxlength="400" style="height:110px"></textarea>
        <p class="note" style="padding:8px 4px 12px">The AI works out each activity, how long and how hard. Calories come from MET × your weight.</p>
        <button class="btn" id="exparse">${icon('spark')}Work it out</button>`;
    } else {
      form = `<label class="field"><span>What was it</span><input class="inp" id="exname" placeholder="Tennis, from my watch" maxlength="40"></label>
        <label class="field"><span>Calories burned</span><input class="inp" id="exkcal" type="number" inputmode="numeric" placeholder="350"></label>
        <button class="btn" id="exman">Add</button>`;
    }
    $('#exbody', el).innerHTML = `
      ${list.length ? `<div class="section" style="margin-top:4px"><h3>${S.day === today() ? 'Today' : esc(niceDay(S.day))}</h3><span class="link">${fmt(list.reduce((s, x) => s + x.kcal, 0))} kcal</span></div>
        ${list.map(x => `<div class="card exrow"><div class="ei">${icon('dumbbell')}</div><div class="l"><b>${esc(x.name)}</b>
          <small>${x.minutes ? fmt(x.minutes) + ' min' : 'entered by hand'}${x.intensity ? ' · ' + x.intensity : ''}</small></div>
          <div class="k">${fmt(x.kcal)} kcal</div><button class="iconbtn clear" data-exdel="${x.id}" aria-label="Remove">${icon('trash')}</button></div>`).join('')}` : ''}
      <div class="section"><h3>Add</h3></div>
      <div class="seg" id="extab" style="margin-bottom:16px">${[['quick', 'Quick'], ['text', 'Describe it'], ['kcal', 'Calories']].map(([k, l]) => `<button class="${EX.tab === k ? 'on' : ''}" data-tab="${k}">${l}</button>`).join('')}</div>
      ${form}
      <p class="note" style="text-align:center;padding-top:16px">${S.profile.add_burned ? 'Burned calories are added to your daily budget.' : 'Burned calories are shown but not added to your budget.'} Change it in Settings.</p>`;
  };
  const add = async body => {
    await POST('/api/exercise', { day: S.day, ts: stampFor(S.day), ...body });
    await loadDay(S.day);
  };
  el.addEventListener('click', async e => {
    const q = sel => e.target.closest(sel);
    let b;
    try {
      if ((b = q('#extab [data-tab]'))) { EX.tab = b.dataset.tab; draw(); }
      else if ((b = q('[data-kind]'))) { EX.kind = b.dataset.kind; draw(); }
      else if ((b = q('#exint [data-i]'))) { EX.intensity = b.dataset.i; draw(); }
      else if ((b = q('[data-min]'))) { EX.minutes = clamp(EX.minutes + Number(b.dataset.min), 5, 600); draw(); }
      else if ((b = q('[data-setmin]'))) { EX.minutes = Number(b.dataset.setmin); draw(); }
      else if ((b = q('[data-exdel]'))) { await DEL('/api/exercise/' + b.dataset.exdel); await loadDay(S.day); draw(); toast('Removed'); }
      else if (q('#exadd')) { await add({ kind: EX.kind, intensity: EX.intensity, minutes: EX.minutes }); draw(); toast('Exercise logged'); }
      else if (q('#exman')) {
        const kcal = Number($('#exkcal', el).value);
        if (!(kcal > 0)) return toast('Type the calories burned');
        await add({ name: $('#exname', el).value.trim() || 'Exercise', kind: 'other', kcal }); draw(); toast('Exercise logged');
      } else if ((b = q('#exparse'))) {
        const text = $('#extx', el).value.trim();
        if (text.length < 2) return toast('Describe what you did');
        b.disabled = true; b.innerHTML = 'Working it out…';
        try { EX.parsed = (await aiCall('/api/exercise/parse', { text }, n => { if (n > 0) b.innerHTML = waitText(n); })).activities; draw(); }
        catch (err) { b.disabled = false; b.innerHTML = `${icon('spark')}Work it out`; throw err; }
      } else if (q('#exaddall')) {
        for (const a of EX.parsed) await POST('/api/exercise', { day: S.day, ts: stampFor(S.day), name: a.name, kind: a.kind, intensity: a.intensity, minutes: a.minutes, source: 'text' });
        EX.parsed = null; await loadDay(S.day); draw(); toast('Exercise logged');
      } else if (q('#exagain')) { EX.parsed = null; draw(); }
    } catch (err) { toast(err.message || 'Something went wrong'); }
  });
  el.addEventListener('input', e => {
    if (e.target.id !== 'exmin') return;
    EX.minutes = clamp(Number(e.target.value) || 0, 0, 600);
    const t = EX.types.find(x => x.key === EX.kind), met = t.mets[['light', 'moderate', 'hard'].indexOf(EX.intensity)];
    $('#exk', el).textContent = fmt(met * S.profile.weight_kg * EX.minutes / 60);
    $('#exf', el).textContent = `${met} MET × ${r1(S.profile.weight_kg)} kg × ${r1(EX.minutes / 60)} h`;
  });
  draw();
}
ACT.exercise = () => openExercise();

/* ---------- steps ---------- */
ACT.steps = () => {
  const st = S.data.steps, hs = nativeStatus();
  const where = { healthconnect: 'Health Connect', sensor: "the phone's step sensor", manual: 'typed in', apple_health: 'Apple Health' }[st.source] || st.source;
  const el = openSheet(`<h2>Steps${S.day === today() ? '' : ' · ' + esc(niceDay(S.day))}</h2>
    <div class="bigkcal"><b>${fmt(st.steps)}</b><span>steps</span><small>about ${fmt(st.kcal)} kcal on top of resting${st.active_kcal ? ` · Health Connect says ${fmt(st.active_kcal)} active kcal` : ''}</small></div>
    ${hs ? `<div class="callout">${hs.granted ? `Reading from <b>${hs.source === 'healthconnect' ? 'Health Connect' : "the phone's step sensor"}</b>.${hs.source === 'sensor' ? ' The sensor only counts from the first time the app runs each day.' : ''}`
        : 'The app can read your steps for you.'}</div>
      <button class="btn" id="stsync">${icon('repeat')}${hs.granted ? 'Sync now' : 'Connect steps'}</button>` : ''}
    ${st.synced ? `<p class="note" style="text-align:center;padding:10px 0 0;${st.stale ? 'color:var(--warn);font-weight:700' : ''}">${esc(syncLine(st))}${st.stale && st.synced.source === 'apple_health' ? ' Check Tailscale on your iPhone.' : ''}</p>` : ''}
    ${hs ? '' : `<button class="btn ${st.synced && st.synced.source === 'apple_health' ? 'ghost' : ''}" id="stapple">${icon('heart')}${st.synced && st.synced.source === 'apple_health' ? 'Apple Health setup' : 'Connect Apple Health (iPhone)'}</button>`}
    <label class="field" style="margin-top:16px"><span>${hs ? 'Or type them in' : 'Type them in'}</span><input class="inp" id="stn" type="number" inputmode="numeric" value="${st.steps || ''}" placeholder="8500"></label>
    <button class="btn ${hs ? 'ghost' : ''}" id="stsave">Save steps</button>
    <p class="note" style="text-align:center">${st.source ? 'Last value came from ' + esc(where) + '. ' : ''}${hs ? '' : 'On an iPhone, Apple Health can send them by itself. In the Android app they come from Health Connect.'}</p>`, { panel: true });
  $('#stsave', el).onclick = async () => {
    await POST('/api/steps', { day: S.day, steps: Math.max(0, Math.round(Number($('#stn', el).value) || 0)), source: 'manual' });
    await closeSheet(); await refresh(); toast('Steps saved');
  };
  if ($('#stapple', el)) $('#stapple', el).onclick = async () => { await closeSheet(); setTimeout(() => ACT.appleHealth(), 60); };
  const sy = $('#stsync', el);
  if (sy) sy.onclick = async () => {
    nativeCall(hs.granted ? 'syncHealth' : 'requestHealth');
    await closeSheet(); toast(hs.granted ? 'Syncing…' : 'Follow the prompt to allow steps');
  };
};

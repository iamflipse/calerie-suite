/* Settings: targets, budget options, details, activity, reminders, units, theme, export, app. */
'use strict';
const TARGET_ROWS = [['kcal', 'Calories', 'var(--accent)', 'kcal'], ['protein', 'Protein', 'var(--protein)', 'g'], ['carbs', 'Carbs', 'var(--carbs)', 'g'],
  ['fat', 'Fat', 'var(--fat)', 'g'], ['fiber', 'Fibre (at least)', 'var(--fiber)', 'g'], ['sugar', 'Sugar (at most)', 'var(--sugar)', 'g'], ['sodium', 'Sodium (at most)', 'var(--sodium)', 'mg']];
const DAYS = ['S', 'M', 'T', 'W', 'T', 'F', 'S'];
const time12 = t => { const [h, m] = String(t || '08:00').split(':').map(Number); return `${((h + 11) % 12) + 1}:${pad(m)} ${h < 12 ? 'AM' : 'PM'}`; };

function renderSettings(el) {
  const p = S.profile, t = p.targets, lb = wUnit() === 'lb', rm = p.reminders, hs = nativeStatus(), isApp = !!native();
  const act = (ACTIVITY.find(a => a[0] === p.activity) || ACTIVITY[1])[1];
  const goal = (GOALS.find(g => g[0] === p.goal) || GOALS[1])[1];
  const row = (k, v, a) => `<button class="li" data-act="${a}"><span class="k">${k}</span><span class="v">${v}${icon('right')}</span></button>`;
  const sw = (k, sub, on, a, extra = '') => `<button class="li" data-act="${a}" ${extra}><span class="k">${k}${sub ? `<small>${sub}</small>` : ''}</span><i class="sw ${on ? 'on' : ''}"></i></button>`;
  const mealsOn = rm.meals.filter(m => m.on);
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent), standalone = navigator.standalone || matchMedia('(display-mode: standalone)').matches;
  el.innerHTML = `<header class="top"><h2 class="title">Settings</h2></header>
    <div class="card" style="display:flex;align-items:center;gap:14px;padding:14px 16px">${avatar(p, 'lg')}
      <div style="flex:1;min-width:0"><b style="font-size:18px">${esc(p.name)}</b><div class="muted small" style="font-weight:600">Signed in on this ${isApp ? 'phone' : 'device'}${p.has_pin ? ' · PIN on' : ''}</div></div>
      <button class="btn sm soft" data-act="switchWho">Switch person</button></div>
    <div class="card list" style="margin-top:10px">
      ${row('Name and colour', esc(p.name), 'editWho')}
      ${row('PIN', p.has_pin ? 'On' : 'Off', 'editPin')}
      ${row('Family sharing', Object.values(p.share).filter(Boolean).length + ' of 6 shared', 'famShare')}
    </div>
    ${ios && !standalone ? `<div class="callout" style="margin-top:10px"><b>Add Forkcast to your Home Screen</b><br>Tap the Share button in Safari, then “Add to Home Screen”. It then opens full screen like an app.</div>` : ''}
    <div class="section"><h3>Daily targets</h3><span class="link">${p.custom_targets ? 'Custom' : 'Calculated'}</span></div>
    <div class="card list" style="margin-bottom:10px">
      <button class="li" data-act="setDiet"><span class="k">Diet style<small>How your calories are shared between protein, carbs and fat</small></span><span class="v">${esc(p.diet_label || 'Balanced')}${icon('right')}</span></button>
    </div>
    <div class="card list">
      ${TARGET_ROWS.map(([k, l, c, u]) => `<button class="li" data-act="setTargets"><span class="k"><i class="dot" style="background:${c};margin-right:10px"></i>${macroLabel(k, l)}${k === 'carbs' && p.carbs_limit ? ' (at most)' : ''}</span><span class="v">${kindOf(k) === 'track' ? (KIND[k] === 'goal' ? 'no goal' : 'no limit') : fmt(t[k]) + ' ' + u}${icon('right')}</span></button>`).join('')}
    </div>

    <div class="card list" style="margin-top:10px">
      <button class="li" data-act="setMicro"><span class="k">Vitamin and mineral targets<small>${p.custom_micro ? 'Edited by you' : 'Recommended for a ' + p.age + '-year-old ' + (p.sex === 'female' ? 'woman' : p.sex === 'male' ? 'man' : 'adult')}</small></span><span class="v">${icon('right')}</span></button>
    </div>

    <div class="section"><h3>Calorie budget</h3></div>
    <div class="card list">
      ${sw('Add burned calories', "Exercise and steps raise the day's budget", p.add_burned, 'togBurned')}
      ${sw('Rollover', `Carry up to ${fmt(p.rollover_cap)} unused kcal into the next day`, p.rollover, 'togRollover')}
      ${p.rollover ? row('Rollover cap', fmt(p.rollover_cap) + ' kcal', 'setRollover') : ''}
    </div>

    <div class="section"><h3>You</h3></div>
    <div class="card list">
      ${row('Sex', cap(p.sex === 'other' ? 'not set' : p.sex), 'setYou')}
      ${row('Age', p.age, 'setYou')}
      ${row('Height', hShow(p.height_cm), 'setYou')}
      ${row('Weight', wShow(p.weight_kg) + ' ' + wUnit(), 'setYou')}
      ${row('Activity', act, 'setYou')}
    </div>
    <div class="section"><h3>Goal</h3></div>
    <div class="card list">
      ${row('Goal', goal, 'setGoal')}
      ${p.goal !== 'maintain' ? row('Target weight', wShow(p.target_weight_kg) + ' ' + wUnit(), 'setGoal') + row('Pace', (lb ? r1(p.pace_kg_week * LB) + ' lb' : r1(p.pace_kg_week) + ' kg') + ' / week', 'setGoal') : ''}
      ${row('Water goal', Math.round((p.water_goal_ml || 2000) / CUP) + ' cups', 'setWater')}
      ${row('Steps goal', fmt(p.steps_goal), 'setStepsGoal')}
    </div>

    <div class="section"><h3>Steps and health data</h3></div>
    <div class="card list">
      ${isApp && hs ? `<div class="li"><span class="k">${hs.source === 'healthconnect' ? 'Health Connect' : hs.source === 'sensor' ? 'Phone step sensor' : 'Not available on this phone'}
          <small>${hs.granted ? (hs.source === 'healthconnect' ? 'Reading steps, active calories and weight' + (hs.write ? '; writing meals' : '') : 'Counting steps while the phone is on') : hs.source === 'none' ? 'You can still type steps in on the home screen' : 'Not connected yet'}</small></span>
          ${hs.source !== 'none' ? `<button class="btn sm ${hs.granted ? 'soft' : ''}" data-act="${hs.granted ? 'healthSync' : 'healthConnect'}">${hs.granted ? 'Sync' : 'Connect'}</button>` : ''}</div>
        ${hs.source === 'healthconnect' && hs.granted ? `<button class="li" data-act="healthConnect"><span class="k">Change what is shared</span><span class="v">${icon('right')}</span></button>` : ''}`
      : `<button class="li" data-act="appleHealth"><span class="k">Apple Health (iPhone)<small>${S.data && S.data.steps.synced && S.data.steps.synced.source === 'apple_health'
            ? (S.data.steps.stale ? 'Sync stopped – check Tailscale on the iPhone' : 'Connected · last synced ' + niceSync(S.data.steps.synced.ts)) : 'Send your steps to Forkcast automatically. Set up once'}</small></span><span class="v">${icon('right')}</span></button>
        <div class="li"><span class="k">Android<small>The Android app (below) reads steps from Health Connect by itself.</small></span></div>`}
    </div>

    <div class="section"><h3>Reminders</h3><span class="link">${isApp ? '' : 'Android app only'}</span></div>
    <div class="card list">
      <button class="li" data-act="setMealRem"><span class="k">Meals<small>${mealsOn.length ? mealsOn.map(m => `${m.label} ${time12(m.time)}`).join(' · ') : 'Off'}</small></span><span class="v">${icon('right')}</span></button>
      <button class="li" data-act="setWaterRem"><span class="k">Water<small>${rm.water.on ? `Every ${rm.water.every_h} h, ${time12(rm.water.from)} – ${time12(rm.water.to)}` : 'Off'}</small></span><span class="v">${icon('right')}</span></button>
      <button class="li" data-act="setSuppRem"><span class="k">Supplements<small>${rm.supps && rm.supps.on ? time12(rm.supps.time) + ' · every day' : 'Off'}</small></span><span class="v">${icon('right')}</span></button>
      <button class="li" data-act="setWeighRem"><span class="k">Weigh-in<small>${rm.weigh.on ? `${time12(rm.weigh.time)} · ${rm.weigh.days.length ? rm.weigh.days.map(d => ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][d]).join(', ') : 'every day'}` : 'Off'}</small></span><span class="v">${icon('right')}</span></button>
    </div>
    ${isApp ? '' : '<p class="note">Reminders are delivered by the Android app as phone notifications. You can set them here; they start working once the app is installed and opened.</p>'}

    <div class="section"><h3>Units & look</h3></div>
    <div class="card list">
      <div class="li"><span class="k">Weight</span><div class="seg">${['lb', 'kg'].map(u => `<button class="${p.units.weight === u ? 'on' : ''}" data-act="setUnit" data-k="weight" data-v="${u}">${u}</button>`).join('')}</div></div>
      <div class="li"><span class="k">Height</span><div class="seg">${[['ft', 'ft · in'], ['cm', 'cm']].map(([u, l]) => `<button class="${p.units.height === u ? 'on' : ''}" data-act="setUnit" data-k="height" data-v="${u}">${l}</button>`).join('')}</div></div>
      <div class="li"><span class="k">Theme</span><div class="seg">${[['system', 'Auto'], ['light', 'Light'], ['dark', 'Dark']].map(([u, l]) => `<button class="${p.theme === u ? 'on' : ''}" data-act="setTheme" data-v="${u}">${l}</button>`).join('')}</div></div>
    </div>
    <div class="section"><h3>Your data</h3></div>
    <div class="card list">
      <a class="li" href="/api/export.csv?kind=meals" download><span class="k">Meals<small>Every item, with fibre, sugar, sodium, vitamins and minerals, CSV</small></span><span class="v">${icon('download')}</span></a>
      <a class="li" href="/api/export.csv?kind=days" download><span class="k">Daily totals<small>Food, water, steps and exercise per day, CSV</small></span><span class="v">${icon('download')}</span></a>
      <a class="li" href="/api/export.csv?kind=exercise" download><span class="k">Exercise log<small>CSV</small></span><span class="v">${icon('download')}</span></a>
      <a class="li" href="/api/export.csv?kind=supplements" download><span class="k">Supplements<small>What was ticked each day, CSV</small></span><span class="v">${icon('download')}</span></a>
      <a class="li" href="/api/export.csv?kind=weights" download><span class="k">Weight log<small>CSV</small></span><span class="v">${icon('download')}</span></a>
      <a class="li" href="/api/export.zip" download><span class="k">All of it in one file<small>The JSON and every CSV, zipped</small></span><span class="v">${icon('download')}</span></a>
      <a class="li" href="/api/export.json" download><span class="k">Everything<small>Profile, meals, weights, exercise, steps, my foods, JSON</small></span><span class="v">${icon('download')}</span></a>
    </div>
    <div class="section"><h3>App</h3></div>
    <div class="card list">
      <a class="li" href="/static/Cal.apk"><span class="k">Android app<small>${isApp ? 'Installed: version ' + esc(nativeCall('appVersion') || '1') + '. Tap to download the latest' : 'Download and install the APK'}</small></span><span class="v">${icon('download')}</span></a>
      <div class="li"><span class="k">Home-screen widget<small>${isApp ? 'Long-press the home screen, choose Widgets, then Forkcast' : 'Comes with the Android app: calories left and macros'}</small></span></div>
      <div class="li"><span class="k">Food AI<small id="aistat">Checking…</small></span></div>
      <div class="li"><span class="k">Nutrition numbers<small id="usdastat">USDA FoodData Central</small></span></div>
    </div>
    <div class="card list" style="margin-top:18px">
      <button class="li" data-act="redo"><span class="k">Redo setup questions</span><span class="v">${icon('right')}</span></button>
      <button class="li" data-act="wipe"><span class="k" style="color:var(--danger)">Delete all my data</span></button>
      <button class="li" data-act="removeWho"><span class="k" style="color:var(--danger)">Remove this profile<small style="color:var(--muted)">Exports the data first</small></span></button>
    </div>
    <p class="note" style="text-align:center;padding:18px 0 0">Forkcast · private, runs on your own machine</p>`;
  GET('/api/ai/status').then(s => {
    const a = $('#aistat'), u = $('#usdastat'); if (!a) return;
    a.textContent = !s.reachable ? `${s.model} — model server is not running` : !s.installed ? `${s.model} — not downloaded` :
      s.loaded ? `${s.model} · in memory (${(s.gpu_mb / 1024).toFixed(1)} GB)` : `${s.model} · asleep, wakes when you scan`;
    u.textContent = s.usda && s.usda.available ? `USDA FoodData Central · ${fmt(s.usda.foods)} foods${s.usda.branded ? ' and ' + fmt(s.usda.branded) + ' branded products' : ''} on this machine`
      : 'USDA database is missing — run tools/build_usda.py';
  }).catch(() => {});
}

async function saveProfile(patch) {
  S.profile = await PUT('/api/profile', patch);
  applyTheme();
  if (S.tab === 'home') await loadDay(S.day);
  render();
}
const keep = () => ({ targets: S.profile.targets });      // a patch that leaves the targets as they are
ACT.setUnit = b => saveProfile({ units: { [b.dataset.k]: b.dataset.v }, ...keep() });
ACT.setTheme = b => saveProfile({ theme: b.dataset.v, ...keep() });
ACT.togBurned = () => saveProfile({ add_burned: !S.profile.add_burned, ...keep() });
ACT.togRollover = () => saveProfile({ rollover: !S.profile.rollover, ...keep() });
ACT.healthConnect = () => { nativeCall('requestHealth'); toast('Follow the prompt on your phone'); };
ACT.healthSync = () => { nativeCall('syncHealth'); toast('Syncing…'); };

function numberPanel(title, label, value, onSave, hint = '') {
  const el = openSheet(`<h2>${esc(title)}</h2><label class="field"><span>${esc(label)}</span><input class="inp" id="np" type="number" inputmode="numeric" value="${value}"></label>
    ${hint ? `<p class="note" style="padding:0 4px 12px">${esc(hint)}</p>` : ''}<button class="btn" id="nps">Save</button>`, { panel: true });
  $('#nps', el).onclick = async () => { const v = Number($('#np', el).value); await closeSheet(); await onSave(v); };
}
ACT.setRollover = () => numberPanel('Rollover cap', 'Most calories to carry over', S.profile.rollover_cap,
  v => saveProfile({ rollover_cap: clamp(v || 0, 0, 2000), ...keep() }), 'Only days you logged food count. An empty day carries nothing forward.');
ACT.setStepsGoal = () => numberPanel('Steps goal', 'Steps a day', S.profile.steps_goal, v => saveProfile({ steps_goal: clamp(v || 10000, 500, 100000), ...keep() }));
ACT.setWater = () => numberPanel('Water goal', 'Cups a day (250 ml each)', Math.round((S.profile.water_goal_ml || 2000) / CUP),
  v => saveProfile({ water_goal_ml: clamp(v || 8, 1, 30) * CUP, ...keep() }));

ACT.setTargets = () => {
  const t = S.profile.targets;
  const el = openSheet(`<h2>Daily targets</h2>
    <div class="grid2">${TARGET_ROWS.filter(([k]) => kindOf(k) !== 'track').map(([k, l, c, u]) =>
      `<label class="field"><span>${macroLabel(k, l)}${k === 'carbs' && S.profile.carbs_limit ? ', at most' : ''}${k === 'kcal' ? '' : ' (' + u + ')'}</span><input class="inp" data-k="${k}" type="number" inputmode="numeric" value="${t[k]}"></label>`).join('')}</div>
    <p class="note" id="tgnote" style="padding:0 4px 12px"></p>
    <button class="btn" id="tgsave">Save targets</button>
    <button class="btn ghost" id="tgcalc" style="margin-top:10px">Recalculate from my details</button>`, { panel: true });
  const note = () => {
    const v = k => Number($(`[data-k=${k}]`, el).value) || 0, m = v('protein') * 4 + v('carbs') * 4 + v('fat') * 9;
    $('#tgnote', el).textContent = `Protein, carbs and fat add up to ${fmt(m)} kcal${Math.abs(m - v('kcal')) > 60 ? ` — ${fmt(Math.abs(m - v('kcal')))} ${m > v('kcal') ? 'over' : 'under'} your calorie target.` : ', which matches.'}`;
  };
  $$('[data-k]', el).forEach(i => i.oninput = note); note();
  $('#tgsave', el).onclick = async () => {
    const targets = {};
    $$('[data-k]', el).forEach(i => targets[i.dataset.k] = Math.max(0, Math.round(Number(i.value) || 0)));
    await closeSheet(); await saveProfile({ targets, custom_targets: true }); toast('Targets saved');
  };
  $('#tgcalc', el).onclick = async () => { await closeSheet(); await saveProfile({ recalculate: true }); toast('Targets recalculated'); };
};

ACT.setYou = () => {
  const p = S.profile, ft = hIsFt(), inches = Math.round(p.height_cm / 2.54);
  const el = openSheet(`<h2>About you</h2>
    <div class="field"><span>Sex</span><div class="seg" id="ysex">${[['male', 'Male'], ['female', 'Female'], ['other', 'Other']].map(([v, l]) => `<button class="${p.sex === v ? 'on' : ''}" data-v="${v}">${l}</button>`).join('')}</div></div>
    <div class="grid2"><label class="field"><span>Age</span><input class="inp" id="yage" type="number" inputmode="numeric" value="${p.age}"></label>
      <label class="field"><span>Weight (${wUnit()})</span><input class="inp" id="yw" type="number" inputmode="decimal" value="${wShow(p.weight_kg)}"></label></div>
    <div class="field"><span>Height</span>${ft ? `<div class="grid2"><input class="inp" id="yft" type="number" inputmode="numeric" value="${Math.floor(inches / 12)}"><input class="inp" id="yin" type="number" inputmode="numeric" value="${inches % 12}"></div>`
      : `<input class="inp" id="ycm" type="number" inputmode="decimal" value="${Math.round(p.height_cm)}">`}</div>
    <label class="field"><span>Activity</span><select class="inp" id="yact">${ACTIVITY.map(([v, l, d]) => `<option value="${v}" ${p.activity === v ? 'selected' : ''}>${l} — ${d}</option>`).join('')}</select></label>
    <button class="btn" id="ysave">Save</button>
    <p class="note" style="text-align:center">${p.custom_targets ? 'Your custom targets stay as they are.' : 'Your daily targets are recalculated when you save.'}</p>`, { panel: true });
  let sex = p.sex;
  $('#ysex', el).onclick = e => { const b = e.target.closest('button'); if (!b) return; sex = b.dataset.v; $$('#ysex button', el).forEach(x => x.classList.toggle('on', x === b)); };
  $('#ysave', el).onclick = async () => {
    const h = ft ? ((Number($('#yft', el).value) || 0) * 12 + (Number($('#yin', el).value) || 0)) * 2.54 : Number($('#ycm', el).value);
    const patch = { sex, age: clamp(Number($('#yage', el).value) || p.age, 13, 100), height_cm: clamp(h || p.height_cm, 120, 230),
      weight_kg: clamp(wParse($('#yw', el).value) || p.weight_kg, 30, 300), activity: $('#yact', el).value };
    if (Math.abs(patch.weight_kg - p.weight_kg) > 0.04) patch.log_weight_day = today();
    await closeSheet(); await saveProfile(patch); toast('Saved');
  };
};

ACT.setGoal = () => {
  const p = S.profile, lb = wUnit() === 'lb';
  const el = openSheet(`<h2>Your goal</h2>
    <div class="field"><div class="seg" id="ggoal">${GOALS.map(([v, l]) => `<button class="${p.goal === v ? 'on' : ''}" data-v="${v}">${l.replace(' weight', '')}</button>`).join('')}</div></div>
    <div id="gmore"><label class="field"><span>Target weight (${wUnit()})</span><input class="inp" id="gt" type="number" inputmode="decimal" value="${wShow(p.target_weight_kg)}"></label>
      <div class="field"><span>Pace: <b id="gpl"></b></span><input type="range" id="gp" min="0.1" max="1" step="0.05" value="${p.pace_kg_week}"><div class="ticks"><span>Gentle</span><span>Steady</span><span>Fast</span></div></div></div>
    <button class="btn" id="gsave">Save and recalculate</button>`, { panel: true });
  let goal = p.goal;
  const upd = () => {
    $('#gmore', el).style.display = goal === 'maintain' ? 'none' : 'block';
    const v = Number($('#gp', el).value);
    $('#gpl', el).textContent = (lb ? r1(v * LB) + ' lb' : r1(v) + ' kg') + ' a week';
  };
  $('#ggoal', el).onclick = e => { const b = e.target.closest('button'); if (!b) return; goal = b.dataset.v; $$('#ggoal button', el).forEach(x => x.classList.toggle('on', x === b)); upd(); };
  $('#gp', el).oninput = upd; upd();
  $('#gsave', el).onclick = async () => {
    const patch = { goal, pace_kg_week: Number($('#gp', el).value), recalculate: true,
      target_weight_kg: goal === 'maintain' ? p.weight_kg : clamp(wParse($('#gt', el).value) || p.target_weight_kg, 30, 300) };
    await closeSheet(); await saveProfile(patch); toast('Goal saved, targets recalculated');
  };
};

/* ---------- reminders: saved on the server, scheduled by the Android app ---------- */
async function saveReminders(rm) {
  await saveProfile({ reminders: rm, ...keep() });
  const r = nativeCall('setReminders', JSON.stringify(S.profile.reminders));
  toast(!native() ? 'Saved. They start once the Android app is installed.' : r === 'need_permission' ? 'Allow notifications when your phone asks' : 'Reminders updated');
}
ACT.setMealRem = () => {
  const rm = JSON.parse(JSON.stringify(S.profile.reminders));
  const el = openSheet(`<h2>Meal reminders</h2><div class="card list" style="margin-bottom:14px">${rm.meals.map((m, i) =>
    `<div class="li"><span class="k">${esc(m.label)}</span><input type="time" data-t="${i}" value="${m.time}"><button data-tog="${i}" aria-label="On or off"><i class="sw ${m.on ? 'on' : ''}"></i></button></div>`).join('')}</div>
    <p class="note" style="padding:0 4px 12px">A nudge to log the meal. Tapping it opens the camera.</p><button class="btn" id="rsave">Save</button>`, { panel: true });
  el.addEventListener('click', e => { const b = e.target.closest('[data-tog]'); if (!b) return; const m = rm.meals[Number(b.dataset.tog)]; m.on = !m.on; b.firstElementChild.classList.toggle('on', m.on); });
  el.addEventListener('change', e => { if (e.target.dataset.t != null && e.target.value) { const m = rm.meals[Number(e.target.dataset.t)]; m.time = e.target.value; } });
  $('#rsave', el).onclick = async () => { await closeSheet(); await saveReminders(rm); };
};
ACT.setWaterRem = () => {
  const rm = JSON.parse(JSON.stringify(S.profile.reminders)), w = rm.water;
  const el = openSheet(`<h2>Water reminders</h2><div class="card list" style="margin-bottom:14px">
      <button class="li" id="wtog"><span class="k">Remind me to drink</span><i class="sw ${w.on ? 'on' : ''}"></i></button>
      <div class="li"><span class="k">Every</span><div class="seg" id="wev" style="width:200px">${[1, 2, 3, 4].map(h => `<button class="${w.every_h === h ? 'on' : ''}" data-h="${h}">${h} h</button>`).join('')}</div></div>
      <div class="li"><span class="k">From</span><input type="time" id="wfrom" value="${w.from}"></div>
      <div class="li"><span class="k">Until</span><input type="time" id="wto" value="${w.to}"></div></div>
    <button class="btn" id="rsave">Save</button>`, { panel: true });
  $('#wtog', el).onclick = e => { w.on = !w.on; $('#wtog .sw', el).classList.toggle('on', w.on); };
  $('#wev', el).onclick = e => { const b = e.target.closest('[data-h]'); if (!b) return; w.every_h = Number(b.dataset.h); $$('#wev button', el).forEach(x => x.classList.toggle('on', x === b)); };
  $('#rsave', el).onclick = async () => { w.from = $('#wfrom', el).value || w.from; w.to = $('#wto', el).value || w.to; await closeSheet(); await saveReminders(rm); };
};
ACT.setWeighRem = () => {
  const rm = JSON.parse(JSON.stringify(S.profile.reminders)), w = rm.weigh;
  const el = openSheet(`<h2>Weigh-in reminder</h2><div class="card list" style="margin-bottom:14px">
      <button class="li" id="wtog"><span class="k">Remind me to weigh in</span><i class="sw ${w.on ? 'on' : ''}"></i></button>
      <div class="li"><span class="k">At</span><input type="time" id="wtime" value="${w.time}"></div>
      <div class="li" style="flex-wrap:wrap"><span class="k" style="flex-basis:100%;margin-bottom:8px">On<small>None selected means every day</small></span>
        <div class="days7" id="wdays">${DAYS.map((d, i) => `<button class="${w.days.includes(i) ? 'on' : ''}" data-d="${i}">${d}</button>`).join('')}</div></div></div>
    <button class="btn" id="rsave">Save</button>`, { panel: true });
  $('#wtog', el).onclick = () => { w.on = !w.on; $('#wtog .sw', el).classList.toggle('on', w.on); };
  $('#wdays', el).onclick = e => {
    const b = e.target.closest('[data-d]'); if (!b) return;
    const d = Number(b.dataset.d);
    w.days = w.days.includes(d) ? w.days.filter(x => x !== d) : [...w.days, d].sort();
    b.classList.toggle('on', w.days.includes(d));
  };
  $('#rsave', el).onclick = async () => { w.time = $('#wtime', el).value || w.time; await closeSheet(); await saveReminders(rm); };
};

ACT.setSuppRem = () => {
  const rm = JSON.parse(JSON.stringify(S.profile.reminders)), w = rm.supps = rm.supps || { on: false, time: '08:00' };
  const el = openSheet(`<h2>Supplement reminder</h2><div class="card list" style="margin-bottom:14px">
      <button class="li" id="wtog"><span class="k">Remind me to take them</span><i class="sw ${w.on ? 'on' : ''}"></i></button>
      <div class="li"><span class="k">Every day at</span><input type="time" id="wtime" value="${w.time}"></div></div>
    <p class="note" style="padding:0 4px 12px">Tapping the reminder opens the Nutrients page, where you can untick one you skipped.</p>
    <button class="btn" id="rsave">Save</button>`, { panel: true });
  $('#wtog', el).onclick = () => { w.on = !w.on; $('#wtog .sw', el).classList.toggle('on', w.on); };
  $('#rsave', el).onclick = async () => { w.time = $('#wtime', el).value || w.time; await closeSheet(); await saveReminders(rm); };
};

ACT.setMicro = () => {
  const t = S.profile.micro_targets;
  const el = openSheet(`${sheetHead('Vitamin and mineral targets')}
    <div class="body"><p class="note" style="padding:0 4px 12px">Daily amounts. Goals are the US recommended intake (RDA, or the adequate intake where there is no RDA) for your age and sex. Saturated fat and cholesterol are limits to stay under: 10% of your calories, and 300 mg.</p>
      <div class="grid2">${MICROS.filter(([k]) => !(S.profile.track_only || []).includes(k)).map(([k, l, u, kind]) => `<label class="field"><span>${l} (${u})${kind === 'limit' ? ' · max' : ''}</span><input class="inp" data-m="${k}" type="number" inputmode="decimal" value="${t[k]}"></label>`).join('')}</div>
      <button class="btn ghost" id="mreset">Reset to the recommended amounts</button></div>
    <div class="foot"><button class="btn" id="msave">Save targets</button></div>`);
  $('#msave', el).onclick = async () => {
    const mt = {};
    $$('[data-m]', el).forEach(i => { mt[i.dataset.m] = Math.max(0, Number(i.value) || 0); });
    for (const k of S.profile.track_only || []) mt[k] = t[k];      // not shown on this diet style: keep what it was
    await closeSheet(); await saveProfile({ micro_targets: mt, ...keep() }); toast('Targets saved');
  };
  $('#mreset', el).onclick = async () => { await closeSheet(); await saveProfile({ reset_micro: true, ...keep() }); toast('Back to the recommended amounts'); };
};

ACT.redo = async () => {
  if (!await confirmPanel('Redo the setup questions?', 'Your meals and weight log are kept. Your targets are worked out again at the end.', 'Start over', false)) return;
  S.profile.onboarded = false; OB.a = null; render();
};
ACT.wipe = async () => {
  if (!await confirmPanel('Delete everything?', 'All meals, photos, weights and settings on this machine are removed. This cannot be undone.', 'Delete all my data')) return;
  await POST('/api/reset', { confirm: 'DELETE' });
  location.reload();
};

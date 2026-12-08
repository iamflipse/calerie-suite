/* Onboarding: one question per screen, then a plan you can edit. */
'use strict';
const OB = { step: 0, a: null, plan: null, t: null, styles: null };
const ACTIVITY = [
  ['sedentary', 'Mostly sitting', 'Desk job, little exercise'],
  ['light', 'Lightly active', '1–3 workouts a week'],
  ['moderate', 'Active', '3–5 workouts a week'],
  ['very', 'Very active', '6–7 workouts a week'],
  ['athlete', 'Athlete', 'Hard training or a physical job'],
];
const GOALS = [['lose', 'Lose weight', 'Eat a little under what you burn'], ['maintain', 'Maintain', 'Stay where you are'], ['gain', 'Gain weight', 'Eat a little over what you burn']];

function obSteps() {
  const s = ['welcome', 'sex', 'age', 'body', 'activity', 'goal'];
  if (OB.a.goal !== 'maintain') s.push('target', 'pace');
  s.push('diet', 'plan');
  return s;
}
function renderOnboarding() {
  if (!OB.a) {
    const p = S.profile;
    OB.a = { sex: p.sex, age: p.age, height_cm: p.height_cm, weight_kg: p.weight_kg, activity: p.activity, goal: p.goal,
      target_weight_kg: p.target_weight_kg, pace_kg_week: p.pace_kg_week, diet: p.diet || 'balanced', units: { ...p.units } };
    OB.step = 0;
  }
  const steps = obSteps(), name = steps[OB.step], a = OB.a, lb = a.units.weight !== 'kg', ft = a.units.height !== 'cm';
  const wv = kg => lb ? Math.round(kg * LB) : Math.round(kg * 10) / 10;
  let body = '', cta = 'Continue';
  if (name === 'welcome') {
    cta = 'Get started';
    body = `<div class="welcome"><img src="/static/icons/icon-192.png" alt=""><h1>Forkcast</h1>
      <p class="lead" style="margin:0">Snap your plate. Know your day.</p>
      <ul><li><i>${icon('camera')}</i>Photo, text or barcode — logged in seconds</li>
      <li><i>${icon('db')}</i>Numbers come from the USDA food database</li>
      <li><i>${icon('chart')}</i>Private: everything stays on your own machine</li></ul></div>`;
  } else if (name === 'sex') {
    body = `<h1>What's your sex?</h1><p class="lead">It changes how many calories your body burns at rest.</p>
      ${[['male', 'Male'], ['female', 'Female'], ['other', 'Prefer not to say']].map(([v, l]) =>
        `<button class="opt ${a.sex === v ? 'on' : ''}" data-act="obPick" data-k="sex" data-v="${v}"><div><b>${l}</b></div></button>`).join('')}`;
  } else if (name === 'age') {
    body = `<h1>How old are you?</h1><p class="lead">Resting burn drops a little each year.</p>
      <div class="bignum"><input id="ob-age" type="number" inputmode="numeric" value="${a.age}" min="13" max="100"><span>years</span></div>
      <input type="range" id="ob-age-r" min="13" max="90" value="${a.age}">`;
  } else if (name === 'body') {
    const inches = Math.round(a.height_cm / 2.54);
    body = `<h1>Height and weight</h1><p class="lead">Used to work out your daily burn.</p>
      <div class="seg" style="margin-bottom:22px"><button class="${lb ? 'on' : ''}" data-act="obUnits" data-u="imperial">lb · ft</button><button class="${lb ? '' : 'on'}" data-act="obUnits" data-u="metric">kg · cm</button></div>
      <label class="field"><span>Height</span>${ft
        ? `<div class="grid2"><input class="inp" id="ob-ft" type="number" inputmode="numeric" value="${Math.floor(inches / 12)}" placeholder="ft"><input class="inp" id="ob-in" type="number" inputmode="numeric" value="${inches % 12}" placeholder="in"></div>`
        : `<input class="inp" id="ob-cm" type="number" inputmode="decimal" value="${Math.round(a.height_cm)}">`}</label>
      <label class="field"><span>Weight (${lb ? 'lb' : 'kg'})</span><input class="inp" id="ob-w" type="number" inputmode="decimal" value="${wv(a.weight_kg)}"></label>`;
  } else if (name === 'activity') {
    body = `<h1>How active are you?</h1><p class="lead">Pick what a normal week looks like.</p>
      ${ACTIVITY.map(([v, l, d]) => `<button class="opt ${a.activity === v ? 'on' : ''}" data-act="obPick" data-k="activity" data-v="${v}"><div><b>${l}</b><small>${d}</small></div></button>`).join('')}`;
  } else if (name === 'goal') {
    body = `<h1>What's your goal?</h1><p class="lead">You can change this any time in Settings.</p>
      ${GOALS.map(([v, l, d]) => `<button class="opt ${a.goal === v ? 'on' : ''}" data-act="obPick" data-k="goal" data-v="${v}"><div><b>${l}</b><small>${d}</small></div></button>`).join('')}`;
  } else if (name === 'target') {
    const lose = a.goal === 'lose';
    if (lose && a.target_weight_kg >= a.weight_kg) a.target_weight_kg = Math.round(a.weight_kg * 0.92);
    if (!lose && a.target_weight_kg <= a.weight_kg) a.target_weight_kg = Math.round(a.weight_kg * 1.06);
    const lo = lose ? a.weight_kg * 0.6 : a.weight_kg, hi = lose ? a.weight_kg : a.weight_kg * 1.4;
    body = `<h1>What weight are you aiming for?</h1><p class="lead">You're at ${wv(a.weight_kg)} ${lb ? 'lb' : 'kg'} now.</p>
      <div class="bignum"><input id="ob-t" type="number" inputmode="decimal" value="${wv(a.target_weight_kg)}"><span>${lb ? 'lb' : 'kg'}</span></div>
      <input type="range" id="ob-t-r" min="${wv(lo)}" max="${wv(hi)}" step="${lb ? 1 : 0.5}" value="${wv(a.target_weight_kg)}">
      <p class="muted small" id="ob-t-d" style="text-align:center;margin-top:10px"></p>`;
  } else if (name === 'pace') {
    body = `<h1>How fast?</h1><p class="lead">Slower is easier to keep up. Faster needs a bigger daily gap.</p>
      <div class="bignum"><input id="ob-p" readonly value=""><span>${lb ? 'lb' : 'kg'} / week</span></div>
      <input type="range" id="ob-p-r" min="0.1" max="1" step="0.05" value="${a.pace_kg_week}">
      <div class="ticks"><span>Gentle</span><span>Steady</span><span>Fast</span></div>
      <div class="callout" id="ob-p-d" style="margin-top:22px"></div>`;
  } else if (name === 'diet') {
    body = `<h1>How do you like to eat?</h1><p class="lead" style="margin-bottom:16px">Your calories stay the same. This only changes how they are shared out. You can switch any time.</p>
      <div id="ob-diet"><p class="muted" style="text-align:center;padding:20px">Working it out…</p></div>`;
  } else if (name === 'plan') {
    cta = 'Start tracking';
    body = `<div class="plan" id="ob-plan"><h1>Your daily plan</h1><p class="lead">Working it out…</p></div>`;
  }
  $('#app').innerHTML = `<div class="ob">
    <div class="prog">${OB.step > 0 ? `<button class="iconbtn" data-act="obBack" aria-label="Back">${icon('left')}</button>` : '<span style="width:44px"></span>'}
      <div class="bar"><i style="width:${Math.round(OB.step / (steps.length - 1) * 100)}%"></i></div><span style="width:44px"></span></div>
    <div class="mid">${body}</div>
    <button class="btn" data-act="obNext" id="ob-next">${cta}</button></div>`;
  window.scrollTo(0, 0);
  obWire(name);
}

function obWire(name) {
  const a = OB.a, lb = a.units.weight !== 'kg';
  const link = (inp, rng, fn) => {
    inp.oninput = () => { rng.value = inp.value; fn(Number(inp.value)); };
    rng.oninput = () => { inp.value = rng.value; fn(Number(rng.value)); };
  };
  if (name === 'age') link($('#ob-age'), $('#ob-age-r'), v => { a.age = clamp(v || 0, 13, 100); });
  if (name === 'target') {
    const upd = v => {
      a.target_weight_kg = lb ? v / LB : v;
      const d = a.target_weight_kg - a.weight_kg;
      $('#ob-t-d').textContent = Math.abs(d) < 0.2 ? '' : `${d < 0 ? 'Lose' : 'Gain'} ${lb ? Math.round(Math.abs(d) * LB) + ' lb' : r1(Math.abs(d)) + ' kg'}`;
    };
    link($('#ob-t'), $('#ob-t-r'), upd); upd(Number($('#ob-t').value));
  }
  if (name === 'pace') {
    const upd = async () => {
      a.pace_kg_week = Number($('#ob-p-r').value);
      $('#ob-p').value = lb ? r1(a.pace_kg_week * LB) : a.pace_kg_week.toFixed(2).replace(/0$/, '');
      clearTimeout(OB.t);
      OB.t = setTimeout(async () => {
        const p = await POST('/api/plan', a);
        const el = $('#ob-p-d'); if (!el) return;
        const when = p.weeks_to_goal ? new Date(Date.now() + p.weeks_to_goal * 7 * 864e5).toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric' }) : null;
        el.innerHTML = `About <b>${fmt(p.kcal)} kcal a day</b>` + (when ? ` gets you there around <b>${when}</b>.` : '.') +
          (p.at_floor ? `<br>That is the lowest I'll set it, so the real pace is about ${lb ? r1(p.kg_per_week * LB) + ' lb' : r1(p.kg_per_week) + ' kg'} a week.` : '');
      }, 150);
    };
    $('#ob-p-r').oninput = upd; upd();
  }
  if (name === 'diet') obDiet();
  if (name === 'plan') obPlan();
}

/* the six styles with the grams each would give this person */
async function obDiet() {
  const a = OB.a;
  if (a.goal === 'maintain') a.target_weight_kg = a.weight_kg;
  OB.styles = (await POST('/api/plan/styles', a)).styles;
  const el = $('#ob-diet'); if (!el) return;
  el.innerHTML = OB.styles.map(s => dietOpt(s, s.key === a.diet, 'data-act="obDiet"')).join('');
}
ACT.obDiet = b => { OB.a.diet = b.dataset.diet; $$('.opt.diet').forEach(o => o.classList.toggle('on', o === b)); };

async function obPlan() {
  const a = OB.a, lb = a.units.weight !== 'kg';
  const p = OB.plan = await POST('/api/plan', a);
  const el = $('#ob-plan'); if (!el) return;
  const when = p.weeks_to_goal ? new Date(Date.now() + p.weeks_to_goal * 7 * 864e5).toLocaleDateString('en-US', { month: 'long', day: 'numeric' }) : null;
  const diff = Math.abs(a.target_weight_kg - a.weight_kg);
  el.innerHTML = `<h1>Your daily plan</h1>
    <p class="lead" style="margin-bottom:16px">${a.goal === 'maintain' ? 'Enough to stay right where you are.' :
      `${a.goal === 'lose' ? 'Lose' : 'Gain'} ${lb ? Math.round(diff * LB) + ' lb' : r1(diff) + ' kg'}${when ? ' by about ' + when : ''}.`}</p>
    <div class="card hero"><div><div class="big" id="pl-k">${fmt(p.kcal)}</div><div class="lab">calories a day</div>
      <div class="sub"><span>You burn about <b>${fmt(p.tdee)}</b></span></div></div>
      <div class="ringwrap">${ring(112, 11, 1, 'var(--accent)')}<div class="mid">${icon('flame')}</div></div></div>
    <p class="muted small" style="margin:14px 4px 8px">Tap any number to change it.</p>
    ${[['kcal', 'Calories', 'var(--accent)', 'kcal'], ['protein', 'Protein', 'var(--protein)', 'g'], ['carbs', p.net_carbs ? 'Net carbs' : p.carbs_limit ? 'Carbs (at most)' : 'Carbs', 'var(--carbs)', 'g'], ['fat', 'Fat', 'var(--fat)', 'g']].map(([k, l, c, u]) =>
      `<div class="card tgt"><span><i class="dot" style="background:${c}"></i>${l}</span><div style="display:flex;align-items:center"><input type="number" inputmode="numeric" data-tg="${k}" value="${p[k]}"><em>${u}</em></div></div>`).join('')}
    <p class="note">${esc(p.diet_label)} style${p.net_carbs ? ' (net carbs are carbs minus fibre)' : ''}: ${(p.track_only || []).includes('fiber') ? 'no fibre goal or sugar limit' : `fibre goal ${fmt(p.fiber)} g, sugar limit ${fmt(p.sugar)} g`}. Based on the Mifflin-St Jeor formula: resting burn ${fmt(p.bmr)} kcal × your activity level${a.goal === 'maintain' ? '' : `, ${a.goal === 'lose' ? 'minus' : 'plus'} ${fmt(Math.abs(p.tdee - p.kcal))} for your goal`}.</p>`;
  $$('[data-tg]', el).forEach(i => i.oninput = () => { if (i.dataset.tg === 'kcal') $('#pl-k').textContent = fmt(i.value); });
}

ACT.obPick = b => { OB.a[b.dataset.k] = b.dataset.v; $$('.opt').forEach(o => o.classList.toggle('on', o === b)); };
ACT.obUnits = b => {
  obRead();
  const m = b.dataset.u === 'metric';
  OB.a.units = { weight: m ? 'kg' : 'lb', height: m ? 'cm' : 'ft' };
  renderOnboarding();
};
function obRead() {
  const a = OB.a, lb = a.units.weight !== 'kg', name = obSteps()[OB.step];
  if (name === 'body') {
    if ($('#ob-cm')) a.height_cm = clamp(Number($('#ob-cm').value) || 170, 120, 230);
    if ($('#ob-ft')) a.height_cm = clamp(((Number($('#ob-ft').value) || 0) * 12 + (Number($('#ob-in').value) || 0)) * 2.54, 120, 230);
    const w = Number($('#ob-w').value) || 0;
    a.weight_kg = clamp(lb ? w / LB : w, 30, 300);
  }
  if (name === 'age') a.age = clamp(Number($('#ob-age').value) || 30, 13, 100);
}
ACT.obBack = () => { obRead(); OB.step = Math.max(0, OB.step - 1); renderOnboarding(); };
ACT.obNext = async b => {
  obRead();
  const steps = obSteps();
  if (steps[OB.step] !== 'plan') { OB.step = Math.min(OB.step + 1, obSteps().length - 1); return renderOnboarding(); }
  b.disabled = true;
  const targets = {};
  $$('[data-tg]').forEach(i => targets[i.dataset.tg] = Math.max(0, Math.round(Number(i.value) || 0)));
  const custom = OB.plan && ['kcal', 'protein', 'carbs', 'fat'].some(k => targets[k] !== OB.plan[k]);
  if (OB.a.goal === 'maintain') OB.a.target_weight_kg = OB.a.weight_kg;
  S.profile = await PUT('/api/profile', { ...OB.a, targets, custom_targets: custom, onboarded: true, log_weight_day: today() });
  OB.a = null;
  S.tab = 'home'; S.day = today();
  await loadDay(S.day);
  applyTheme(); render();
  toast('Plan saved. Tap + to log your first meal.', 3200);
};

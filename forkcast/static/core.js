/* Forkcast core: helpers, state, sheets, icons. Plain scripts, shared globals. */
'use strict';
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = n => Math.round(Number(n) || 0).toLocaleString('en-US');
const r1 = n => (Math.round((Number(n) || 0) * 10) / 10).toString();
const clamp = (n, a, b) => Math.max(a, Math.min(b, n));
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : s;

const S = { profile: null, day: null, data: null, range: {}, tab: 'home', weekOf: null, page: 0 };
const NUT7 = ['kcal', 'protein', 'carbs', 'fat', 'fiber', 'sugar', 'sodium'];   // sodium in mg, the rest in g

/* ---------- dates (always the phone's local date) ---------- */
const pad = n => String(n).padStart(2, '0');
const dstr = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const today = () => dstr(new Date());
const dparse = s => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };
const addDays = (s, n) => { const d = dparse(s); d.setDate(d.getDate() + n); return dstr(d); };
const weekStart = s => addDays(s, -dparse(s).getDay());           // Sunday
const niceDay = s => {
  const t = today();
  if (s === t) return 'Today';
  if (s === addDays(t, -1)) return 'Yesterday';
  return dparse(s).toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' });
};
const niceTime = ts => new Date(ts).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });

/* ---------- units ---------- */
const LB = 2.20462;
const wUnit = () => S.profile?.units?.weight === 'kg' ? 'kg' : 'lb';
const wShow = kg => wUnit() === 'kg' ? r1(kg) : r1(kg * LB);
const wParse = v => wUnit() === 'kg' ? Number(v) : Number(v) / LB;
const hIsFt = () => S.profile?.units?.height !== 'cm';
const hShow = cm => {
  if (!hIsFt()) return Math.round(cm) + ' cm';
  const inches = Math.round(cm / 2.54);
  return `${Math.floor(inches / 12)}'${inches % 12}"`;
};

/* ---------- amounts: weight is stored in grams; g, oz, ml, fl oz and cup are how it is shown and typed ---------- */
const OZ_G = 28.3495, FLOZ_ML = 29.5735, CUP_ML = 236.588;
const UNIT_LABEL = { g: 'g', oz: 'oz', ml: 'ml', floz: 'fl oz', cup: 'cup' };
const usUnits = () => S.profile?.units?.weight !== 'kg';          // lb means US units throughout
/* grams in one of a unit. Volume units need the food's density (grams per ml), which comes from USDA. */
function gramsPer(it, u) {
  const d = Number(it.g_per_ml) || 1;
  return u === 'oz' ? OZ_G : u === 'ml' ? d : u === 'floz' ? FLOZ_ML * d : u === 'cup' ? CUP_ML * d : 1;
}
/* Units offered for an item. Liquids get all five. Solids get g and oz, plus cup when USDA says what a
   cup of it weighs (rice, berries); fl oz and ml of a solid would only confuse. */
function unitsFor(it) {
  if (it.liquid) return usUnits() ? ['floz', 'cup', 'ml', 'g', 'oz'] : ['ml', 'cup', 'floz', 'g', 'oz'];
  const w = usUnits() ? ['oz', 'g'] : ['g', 'oz'];
  return it.g_per_ml ? [...w, 'cup'] : w;
}
const defaultUnit = it => it.liquid ? (usUnits() ? 'floz' : 'ml') : (usUnits() ? 'oz' : 'g');
const unitOf = it => it.unit && unitsFor(it).includes(it.unit) ? it.unit : defaultUnit(it);
function amountIn(it, u = unitOf(it), grams = it.grams) {
  const v = (Number(grams) || 0) / gramsPer(it, u);
  return u === 'cup' || v < 1 ? Math.round(v * 100) / 100 : (u === 'g' || u === 'ml') && v >= 10 ? Math.round(v) : Math.round(v * 10) / 10;
}
const amountText = (it, grams = it.grams) => `${amountIn(it, unitOf(it), grams).toLocaleString('en-US')} ${UNIT_LABEL[unitOf(it)]}`;

/* ---------- the 15 key vitamins and minerals: key, label, unit, kind, group (same list as micros.py) ---------- */
const MICROS = [['vit_a', 'Vitamin A', 'µg', 'goal', 'Vitamins'], ['vit_c', 'Vitamin C', 'mg', 'goal', 'Vitamins'], ['vit_d', 'Vitamin D', 'µg', 'goal', 'Vitamins'],
  ['vit_e', 'Vitamin E', 'mg', 'goal', 'Vitamins'], ['vit_k', 'Vitamin K', 'µg', 'goal', 'Vitamins'], ['b12', 'Vitamin B12', 'µg', 'goal', 'Vitamins'],
  ['folate', 'Folate', 'µg', 'goal', 'Vitamins'], ['iron', 'Iron', 'mg', 'goal', 'Minerals'], ['calcium', 'Calcium', 'mg', 'goal', 'Minerals'],
  ['magnesium', 'Magnesium', 'mg', 'goal', 'Minerals'], ['potassium', 'Potassium', 'mg', 'goal', 'Minerals'], ['zinc', 'Zinc', 'mg', 'goal', 'Minerals'],
  ['omega3', 'Omega-3', 'g', 'goal', 'Fats'], ['satfat', 'Saturated fat', 'g', 'limit', 'Fats'], ['chol', 'Cholesterol', 'mg', 'limit', 'Fats']];
/* An item's micros from per-100 g values and its grams. null stays null: unknown is not zero. */
function microFor(per100, grams) {
  if (!per100) return null;
  const out = {};
  for (const [k] of MICROS) out[k] = per100[k] == null ? null : Math.round(per100[k] * grams / 100 * 1000) / 1000;
  return out;
}

/* ---------- api ---------- */
async function api(method, url, body) {
  let res;
  try {
    res = await fetch(url, {
      method, headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (e) { throw new Error("Can't reach the server. Is Tailscale on?"); }
  let data = null;
  try { data = await res.json(); } catch (e) { /* empty body */ }
  if (res.status === 401 && !url.startsWith('/api/me')) {     // this device is no longer signed in as anyone
    if (S.profile) location.reload();
    throw new Error('Choose who is using Forkcast');
  }
  if (!res.ok) { const err = new Error((data && (data.detail || data.error)) || `Server error ${res.status}`); err.status = res.status; throw err; }
  return data;
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
/* A job for the vision model. The model takes one at a time, so while ours is pending we ask how many
   are ahead and tell onWait(n): n > 0 = waiting for our turn, 0 = being worked on now. */
async function aiCall(url, body, onWait) {
  const ticket = Math.random().toString(36).slice(2) + Date.now().toString(36);
  let live = true;
  (async () => {
    while (live) {
      await sleep(1100);
      if (!live) break;
      try { const q = await GET('/api/ai/queue?ticket=' + ticket); if (live && onWait && q.ahead != null) onWait(q.ahead); } catch (e) { /* keep waiting */ }
    }
  })();
  try { return await POST(url, { ...body, ticket }); } finally { live = false; }
}
const waitText = n => `Waiting for your turn… ${n} ${n === 1 ? 'person is' : 'people are'} ahead of you.`;
/* a person's coloured initial */
const avatar = (p, cls = '') => `<span class="av ${cls}" style="background:${esc(p.color || '#888')}">${esc(p.initial || (p.name || '?')[0].toUpperCase())}</span>`;
const GET = u => api('GET', u), POST = (u, b) => api('POST', u, b || {}), PUT = (u, b) => api('PUT', u, b), DEL = u => api('DELETE', u);

/* ---------- icons ---------- */
const ICONS = {
  flame: '<path d="M12 2c1 3.5 5.5 5.6 5.5 11A5.5 5.5 0 0 1 12 18.5 5.5 5.5 0 0 1 6.5 13c0-2 .8-3.4 2-4.6.3 1.6 1 2.4 1.9 2.8C10 8 10.500 4.500 12 2z" transform="translate(0 1.500)"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  camera: '<path d="M4 8h3l1.500-2.500h7L17 8h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z"/><circle cx="12" cy="13" r="3.600"/>',
  barcode: '<path d="M4 6v12M7.500 6v12M11 6v12M14 6v12M17 6v12M20 6v12" stroke-width="1.800"/>',
  pencil: '<path d="M4 20l1-4L16.500 4.500a2 2 0 0 1 3 3L8 19l-4 1z"/><path d="M14.500 6.500l3 3"/>',
  search: '<circle cx="11" cy="11" r="6.500"/><path d="M20 20l-4.200-4.200"/>',
  bookmark: '<path d="M7 4h10a1 1 0 0 1 1 1v15l-6-4-6 4V5a1 1 0 0 1 1-1z"/>',
  home: '<path d="M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4v-6h-6v6H5a1 1 0 0 1-1-1v-8z"/>',
  chart: '<path d="M5 20V11M12 20V4M19 20v-6"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M12 3v2.500M12 18.500V21M3 12h2.500M18.500 12H21M5.600 5.600l1.800 1.800M16.600 16.600l1.800 1.800M5.600 18.400l1.800-1.800M16.600 7.400l1.800-1.800"/>',
  left: '<path d="M15 5l-7 7 7 7"/>',
  right: '<path d="M9 5l7 7-7 7"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
  trash: '<path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13"/>',
  check: '<path d="M5 12.500l4.500 4.500L19 7.500"/>',
  drop: '<path d="M12 3c3 4 6 7 6 11a6 6 0 0 1-12 0c0-4 3-7 6-11z"/>',
  image: '<rect x="3.500" y="4.500" width="17" height="15" rx="2.500"/><circle cx="9" cy="10" r="1.600"/><path d="M4 17l5-4.500 4 3.500 3-2.500 4 3.500"/>',
  bolt: '<path d="M13 3L5 13.500h6L10 21l8-10.500h-6L13 3z"/>',
  spark: '<path d="M12 3l1.800 5.200L19 10l-5.200 1.800L12 17l-1.800-5.200L5 10l5.200-1.800L12 3z"/><path d="M19 16l.700 2.300L22 19l-2.300.700L19 22l-.700-2.300L16 19l2.300-.700L19 16z" stroke-width="1.500"/>',
  scale: '<rect x="4" y="4" width="16" height="16" rx="4"/><path d="M8.500 9.500a5 5 0 0 1 7 0L13 12h-2L8.500 9.500z"/>',
  fork: '<path d="M7 3v6a2.500 2.500 0 0 0 5 0V3M9.500 3v18M17 3c-2 1.500-3 4-3 7h3v11"/>',
  clock: '<circle cx="12" cy="12" r="8.500"/><path d="M12 7.500V12l3 2"/>',
  download: '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',
  swap: '<path d="M7 7h12l-3-3M17 17H5l3 3"/>',
  shoe: '<path d="M3 17v-3.500c2.500 0 4-1.500 4.500-4L10 8l2.500 4.500c1.200 1.300 3.500 1.500 5.500 2 2 .500 3 1.500 3 2.500H3z"/><path d="M3 17h18"/>',
  bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.500 2h-15L6 16z"/><path d="M10 20.500a2 2 0 0 0 4 0"/>',
  tag: '<rect x="5" y="3.500" width="14" height="17" rx="2"/><path d="M8 8h8M8 11.500h8M8 15h5"/>',
  dumbbell: '<path d="M6.500 8v8M3.500 10v4M17.500 8v8M20.500 10v4M6.500 12h11"/>',
  heart: '<path d="M12 20s-7-4.300-7-9.500A4 4 0 0 1 12 8a4 4 0 0 1 7 2.500c0 5.200-7 9.500-7 9.500z"/>',
  users: '<circle cx="9" cy="8.500" r="3.200"/><path d="M3 19.500c0-3.300 2.700-5.500 6-5.500s6 2.200 6 5.500"/><circle cx="17" cy="9.500" r="2.500"/><path d="M16.500 14.200c2.700.300 4.500 2.200 4.500 5"/>',
  lock: '<rect x="5.500" y="10.500" width="13" height="9.500" rx="2"/><path d="M8.500 10.500V8a3.500 3.500 0 0 1 7 0v2.500"/>',
  share: '<circle cx="6.500" cy="12" r="2.500"/><circle cx="17" cy="6" r="2.500"/><circle cx="17" cy="18" r="2.500"/><path d="M8.700 10.800l6-3.500M8.700 13.200l6 3.500"/>',
  copy: '<rect x="8.500" y="8.500" width="11" height="11" rx="2"/><path d="M15.500 8.500V6a1.500 1.500 0 0 0-1.500-1.500H6A1.500 1.500 0 0 0 4.500 6v8A1.500 1.500 0 0 0 6 15.500h2.500"/>',
  repeat: '<path d="M4 12a8 8 0 0 1 13.500-5.800L20 8.500M20 4v4.500h-4.500M20 12a8 8 0 0 1-13.500 5.800L4 15.500M4 20v-4.500h4.500"/>',
  columns: '<rect x="3.500" y="4.500" width="7.500" height="15" rx="1.500"/><rect x="13" y="4.500" width="7.500" height="15" rx="1.500"/>',
  db: '<ellipse cx="12" cy="6" rx="7" ry="2.800"/><path d="M5 6v6c0 1.500 3.100 2.800 7 2.800s7-1.300 7-2.800V6M5 12v6c0 1.500 3.100 2.800 7 2.800s7-1.300 7-2.800v-6"/>',
};
const icon = (n, cls = '') => `<svg class="ico ${cls}" viewBox="0 0 24 24" aria-hidden="true">${(ICONS[n] || '').replace(/(\d)\.(\d)00/g, '$1.$2')}</svg>`;

/* ---------- rings ---------- */
function ring(size, stroke, frac, color, extra = '') {
  const r = (size - stroke) / 2, c = 2 * Math.PI * r, f = clamp(frac || 0, 0, 1);
  return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" style="transform:rotate(-90deg)">
    <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="var(--track)" stroke-width="${stroke}" ${extra}/>
    <circle class="ring-arc" cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${color}" stroke-width="${stroke}"
      stroke-linecap="round" stroke-dasharray="${c}" stroke-dashoffset="${c * (1 - f)}" ${f <= 0 ? 'opacity="0"' : ''}/></svg>`;
}

/* ---------- what a number means against its target ----------
   goal    protein, fibre      something to reach; going past it is good and is never a warning
   budget  calories, carbs, fat something to stay near; a little over is fine
   limit   sugar, sodium        a ceiling; under is good, amber when over, red only when far over
   track   set by the diet style  just an amount: no goal, no limit, no bar, no colour
   Bars and rings always use the nutrient's own colour for progress. Green, amber and red only mark the state. */
const TONE = { neutral: 'var(--ink)', good: 'var(--good)', warn: 'var(--warn)', bad: 'var(--danger)' };
const KIND = { protein: 'goal', fiber: 'goal', carbs: 'budget', fat: 'budget', sugar: 'limit', sodium: 'limit' };
const KCAL_PER_G = { carbs: 4, fat: 9 };
/* Diet style. On keto the carbs that count are net carbs: carbs minus fibre. `p` is whose day it is (default: mine). */
const carbLabel = p => (p || S.profile).net_carbs ? 'Net carbs' : 'Carbs';
const carbsOf = (t, p) => (p || S.profile).net_carbs ? Math.max(0, (t.carbs || 0) - (t.fiber || 0)) : (t.carbs || 0);
const macroEaten = (k, t, p) => k === 'carbs' ? carbsOf(t, p) : (t[k] || 0);
const macroLabel = (k, l, p) => k === 'carbs' ? carbLabel(p) : l;
/* Which kind a nutrient is for this person. A diet style can turn carbs into a limit (carnivore), and can mark
   nutrients as track only: an amount with no goal or limit, so nothing to be low on or over. */
const kindOf = (k, p) => { p = p || S.profile; return (p.track_only || []).includes(k) ? 'track' : k === 'carbs' && p.carbs_limit ? 'limit' : KIND[k] || 'budget'; };
/* carbs as a ceiling, in words for the home-screen widget; empty for styles where carbs are a budget */
const carbsText = t => { if (!S.profile.carbs_limit) return ''; const v = Math.round(carbsOf(t)), m = Math.round(S.profile.targets.carbs); return v > m ? `${v - m}g over` : `${v}g of ${m} max`; };

/* calories: left; up to 5% over is "on target"; amber past that; red only past 20% over */
function calState(eaten, budget) {
  eaten = Math.round(eaten); budget = Math.round(budget);
  const left = budget - eaten, over = -left, frac = over / Math.max(1, budget);
  if (left > 0) return { tone: 'neutral', left, over: 0, big: fmt(left), label: 'calories left', short: `${fmt(left)} left` };
  if (frac <= 0.05) return { tone: 'neutral', left: 0, over, word: true, big: 'On target', label: over ? `${fmt(over)} over budget` : 'budget reached', short: 'on target' };
  return { tone: frac > 0.2 ? 'bad' : 'warn', left: 0, over, big: fmt(over), label: 'calories over', short: `${fmt(over)} over` };
}

/* One nutrient against its target -> what to say and in which tone.
   kcalLeft (optional) caps the carbs and fat that are "left": with 150 kcal left there is room for 37 g of carbs at most. */
function nutState(k, eaten, target, kcalLeft = null, unit = 'g', p = null) {
  const kind = kindOf(k, p), v = Math.round(eaten), t = Math.round(target), d = t - v, of = `${fmt(v)} of ${fmt(t)}${unit}`;
  if (kind === 'track') return { k, kind, tone: 'neutral', track: true, num: fmt(v), unit, word: '', sub: KIND[k] === 'goal' ? 'no goal' : 'no limit' };
  if (kind === 'goal') {
    if (d <= 0) return { kind, tone: 'good', hit: true, head: 'Goal hit ✓', extra: d < 0 ? `+${fmt(-d)}${unit}` : '', sub: of };
    return { kind, tone: 'neutral', num: fmt(d), unit, word: 'to go', sub: k === 'protein' && kcalLeft != null && kcalLeft <= 0 ? 'lean protein only' : of };
  }
  if (kind === 'limit') {
    if (d >= 0) return { kind, tone: 'neutral', num: fmt(v), unit, word: '', sub: k === 'carbs' ? `keep under ${fmt(t)}${unit}` : `limit ${fmt(t)}${unit}` };
    return { kind, tone: -d / Math.max(1, t) > 0.5 ? 'bad' : 'warn', num: fmt(-d), unit, word: 'over', sub: of };
  }
  if (d < 0) return { kind, tone: -d / Math.max(1, t) > 0.1 ? 'warn' : 'neutral', num: fmt(-d), unit, word: 'over', sub: of };
  if (d === 0) return { kind, tone: 'neutral', head: 'At target', sub: of };
  const room = kcalLeft == null ? d : Math.min(d, Math.floor(Math.max(0, kcalLeft) / (KCAL_PER_G[k] || 4)));
  if (room <= 0) return { k, kind, tone: 'neutral', quiet: true, noRoom: true, head: 'No room today', sub: `${fmt(v)}${unit} eaten` };
  return { k, kind, tone: 'neutral', num: fmt(room), unit, word: 'left', sub: of, capped: room < d };
}

/* A progress bar in the nutrient's own colour. Past the target the bar is rescaled so the target sits inside it
   and the part beyond is a separate segment in the state's colour (green for a goal, amber or red for too much). */
function meter(v, t, color, st = {}) {
  const f = (v || 0) / Math.max(1, t);
  if (f < 1 && !st.hit) return `<div class="bar"><i style="width:${clamp(f * 100, 0, 100)}%;background:${color}"></i></div>`;
  const oc = st.tone === 'good' ? 'var(--good)' : st.tone === 'warn' ? 'var(--warn)' : st.tone === 'bad' ? 'var(--danger)' : `color-mix(in srgb, ${color} 55%, var(--ink))`;
  const ov = clamp((1 - 1 / Math.min(Math.max(f, 1), 2)) * 100, st.hit ? 12 : 4, 50);
  return `<div class="bar split"><i style="width:${100 - ov}%;background:${color}"></i><i class="ov" style="width:${ov}%;background:${oc}"></i></div>`;
}

/* One small card: label, what it means right now, the detail, the bar. Used on Home and on a shared family day. */
function targetCard(label, color, v, t, st) {
  const c = st.quiet ? 'var(--muted)' : TONE[st.tone];
  return `<div class="card macro tc"><div class="l">${label}</div>
    ${st.head ? `<div class="h w" style="color:${c}">${st.head}</div>` : `<div class="h" style="color:${c}">${st.num}<small>${st.unit}</small>${st.word ? `<em>${st.word}</em>` : ''}</div>`}
    <div class="s">${st.extra ? `<b>${st.extra}</b>` : ''}<span>${st.sub || ''}</span></div>${st.noRoom || st.track ? '' : meter(v, t, color, st)}</div>`;
}

/* The calorie ring. Up to the budget it fills in the accent colour. Past it the ring stays full and a second lap
   is drawn on top for the part that is over, so "a bit over" and "far over" look different. */
function calRing(size, stroke, eaten, budget, extra = '') {
  const f = (eaten || 0) / Math.max(1, budget);
  if (f <= 1 || !eaten) return ring(size, stroke, f, 'var(--accent)', extra);
  const cs = calState(eaten, budget), r = (size - stroke) / 2, c = 2 * Math.PI * r, o = clamp(f - 1, 0.03, 1) * c, g = Math.max(1.5, stroke * 0.28);
  const col = cs.tone === 'bad' ? 'var(--danger)' : cs.tone === 'warn' ? 'var(--warn)' : 'color-mix(in srgb, var(--accent) 55%, var(--ink))';
  const arc = (len, color) => `<circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${color}" stroke-width="${stroke}" stroke-linecap="round" stroke-dasharray="${len} ${c}"/>`;
  return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" style="transform:rotate(-90deg)">
    <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="var(--accent)" stroke-width="${stroke}"/>
    ${o < c - g ? arc(o + g, 'var(--card)') : ''}${arc(o, col)}</svg>`;
}

/* The big calories card. */
function heroCard(eaten, budget, budgetWord, adds = '') {
  const cs = calState(eaten, budget);
  return `<section class="card hero"><div><div class="big ${cs.word ? 'word' : ''}" style="color:${TONE[cs.tone]}">${cs.big}</div><div class="lab">${cs.label}</div>
      <div class="sub"><span><b>${fmt(eaten)}</b> eaten</span><span><b>${fmt(budget)}</b> ${budgetWord}</span></div>${adds}</div>
    <div class="ringwrap">${calRing(112, 11, eaten, budget)}<div class="mid">${icon('flame')}</div></div></section>`;
}

/* The line under the macro cards that explains "no room" and capped amounts. */
function roomNote(cs, states) {
  const full = states.filter(s => s.noRoom).map(s => s.k), capped = states.filter(s => s.capped).map(s => s.k);     // only budgets: carbs and fat, or fat alone
  if (full.length) return `<p class="note roomnote">${cs.over ? 'You are over your calories' : 'Your calories are used up'}, so there is no room for more ${full.join(' or ')} today.</p>`;
  if (capped.length) return `<p class="note roomnote">${cap(capped.join(' and '))} left ${capped.length > 1 ? 'are' : 'is'} capped by the ${fmt(cs.left)} kcal you have left.</p>`;
  return '';
}

/* ---------- toast ---------- */
let toastT;
function toast(msg, ms = 2400) {
  const t = $('#toast');
  t.textContent = msg; t.classList.add('show');
  clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove('show'), ms);
}

/* ---------- sheets (full screens and bottom panels), tied to the back button ---------- */
const stack = [];
function openSheet(html, { cls = '', panel = false, onClose } = {}) {
  const el = document.createElement('div');
  el.className = panel ? 'scrim' : 'sheet ' + cls;
  el.innerHTML = panel ? `<div class="panel"><div class="grab"></div>${html}</div>` : `<div class="wrap">${html}</div>`;
  if (panel) el.addEventListener('click', e => { if (e.target === el) closeSheet(); });
  document.body.append(el);
  stack.push({ el, onClose });
  history.pushState({ depth: stack.length }, '');
  requestAnimationFrame(() => requestAnimationFrame(() => el.classList.add('open')));
  return el;
}
function closeSheet(n = 1) {
  n = Math.min(n, stack.length);
  if (n > 0) history.go(-n);
  return new Promise(res => setTimeout(res, 60));
}
const closeAllSheets = () => closeSheet(stack.length);
window.addEventListener('popstate', e => {
  const depth = (e.state && e.state.depth) || 0;
  while (stack.length > depth) {
    const top = stack.pop();
    top.el.classList.remove('open');
    try { top.onClose && top.onClose(); } catch (err) { console.error(err); }
    setTimeout(() => top.el.remove(), 260);
  }
});
/* click delegation: <button data-act="name"> calls ACT.name(el, event) */
const ACT = {};
document.addEventListener('click', e => {
  const b = e.target.closest('[data-act]');
  if (!b || b.disabled) return;
  const fn = ACT[b.dataset.act];
  if (fn) { e.preventDefault(); Promise.resolve(fn(b, e)).catch(err => { console.error(err); toast(err.message || 'Something went wrong'); }); }
});
ACT.close = () => closeSheet();

function sheetHead(title, right = '') {
  return `<div class="head"><button class="iconbtn" data-act="close" aria-label="Back">${icon('left')}</button><h2>${esc(title)}</h2>${right || '<span style="width:44px"></span>'}</div>`;
}
function confirmPanel(title, text, yes, danger = true) {
  return new Promise(resolve => {
    let ok = false;
    const el = openSheet(`<h2>${esc(title)}</h2><p class="muted" style="margin:0 4px 18px">${esc(text)}</p>
      <button class="btn ${danger ? '' : ''}" id="cy" style="${danger ? 'background:var(--danger);color:#fff' : ''}">${esc(yes)}</button>
      <button class="btn ghost" data-act="close" style="margin-top:10px">Cancel</button>`, { panel: true, onClose: () => resolve(ok) });
    $('#cy', el).onclick = () => { ok = true; closeSheet(); };
  });
}

/* ---------- the Android app, when we are running inside it ---------- */
const native = () => window.ForkcastApp || null;
function nativeCall(name, ...args) {
  try { const n = native(); if (n && typeof n[name] === 'function') return n[name](...args); } catch (e) { console.warn('native', name, e); }
  return null;
}
function nativeStatus() {
  try { return JSON.parse(nativeCall('healthStatus') || 'null'); } catch (e) { return null; }
}
/* Keep the home-screen widget in step with what the app shows. */
function pushWidget() {
  if (!S.data || S.day !== today() || !S.profile.onboarded) return;
  const t = S.profile.targets, d = S.data;
  nativeCall('updateWidget', JSON.stringify({ day: S.day, kcal_left: Math.round(d.budget.total - d.totals.kcal), eaten: Math.round(d.totals.kcal),
    budget: d.budget.total, protein_left: Math.round(t.protein - d.totals.protein), carbs_left: Math.round(t.carbs - carbsOf(d.totals)), carbs_text: carbsText(d.totals),
    fat_left: Math.round(t.fat - d.totals.fat), steps: d.steps.steps, streak: d.streak.current }));
}
/* Copy a logged meal into Health Connect (the app does nothing unless writing nutrition was allowed). */
function mirrorMeal(m) {
  nativeCall('writeNutrition', JSON.stringify({ id: m.id, name: m.name, ts: m.ts, kcal: m.kcal, protein: m.protein, carbs: m.carbs,
    fat: m.fat, fiber: m.fiber, sugar: m.sugar, sodium: m.sodium }));
}
/* The app hands us steps (and weight) it read from Health Connect or the step sensor. */
window.__health = async p => {
  try {
    if (p && Array.isArray(p.days) && p.days.length) await POST('/api/steps', { days: p.days, source: p.source });
    if (p && p.weight && p.weight.kg > 20) await POST('/api/weight', { day: p.weight.day, kg: p.weight.kg, only_if_missing: true });
    if (S.profile && S.profile.onboarded && S.tab === 'home' && !stack.length) await refresh();
  } catch (e) { console.warn('health sync', e); }
};
window.__healthStatus = () => { if (S.tab === 'settings' && !stack.length) render(); nativeCall('syncHealth'); };
function syncNative() {
  if (!native() || !S.profile || !S.profile.onboarded) return;
  nativeCall('setReminders', JSON.stringify(S.profile.reminders || {}));
  nativeCall('syncHealth');
}

/* ---------- theme ---------- */
function applyTheme() {
  const pref = S.profile?.theme || 'system';
  const dark = pref === 'dark' || (pref === 'system' && matchMedia('(prefers-color-scheme: dark)').matches);
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  const c = dark ? '#0D0E10' : '#F4F2EC';
  $('meta[name=theme-color]').content = c;
  try { window.ForkcastApp && window.ForkcastApp.setBars(c, dark); } catch (e) { /* not in the Android app */ }
}
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', applyTheme);

/* ---------- data loading ---------- */
async function loadDay(day = S.day) {
  S.day = day;
  const ws = weekStart(day);
  const [d, r] = await Promise.all([GET('/api/day?date=' + day), GET(`/api/range?start=${ws}&end=${addDays(ws, 6)}`)]);
  S.data = d; S.range = r.days; S.weekOf = ws;
  pushWidget();
}
async function refresh() { await loadDay(S.day); render(); }

function plsiUrl(hash) {
  const th = document.documentElement.dataset.theme || 'light';
  const base = location.port === '8451'
    ? `${location.protocol}//${location.hostname}:8456/`
    : `${location.protocol}//${location.hostname}:8097/`;
  return `${base}?embed=1&theme=${encodeURIComponent(th)}${hash ? '#' + hash : ''}`;
}
function renderPlsi(el) {
  const h = S.plsiHash || '';
  S.plsiHash = '';
  el.innerHTML = `<div style="margin:-14px -16px -108px;height:calc(100vh - 68px);"><iframe id="plsiFrame" src="${plsiUrl(h)}" style="width:100%;height:100%;border:0;display:block;background:var(--bg)"></iframe></div>`;
}

/* ---------- shell ---------- */
function render() {
  if (!S.profile.onboarded) return renderOnboarding();
  const app = $('#app');
  const view = { home: renderHome, progress: renderProgress, plsi: renderPlsi, family: renderFamily, settings: renderSettings }[S.tab];
  const unseen = (S.data && S.data.cheers_unseen) || 0;
  app.innerHTML = `<div class="page" id="view"></div>
    <nav class="nav"><div class="in">
      <div class="tabs">
        ${[['home', 'home', 'Home'], ['progress', 'chart', 'Progress'], ['plsi', 'spark', 'PLSI'], ['family', 'users', 'Family'], ['settings', 'gear', 'Settings']].map(([t, i, l]) =>
          `<button class="${S.tab === t ? 'on' : ''}" data-act="tab" data-tab="${t}">${icon(i)}${t === 'family' && unseen ? '<i class="badge"></i>' : ''}<span>${l}</span></button>`).join('')}
      </div>
      <button class="fab" data-act="add" aria-label="Log food">${icon('plus')}</button>
    </div></nav>`;
  view($('#view'));
}
ACT.tab = async b => {
  S.tab = b.dataset.tab;
  if (S.tab === 'home') await loadDay(S.day);
  render(); window.scrollTo(0, 0);
};

async function boot() {
  history.replaceState({ depth: 0 }, '');
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
  try {
    // who is this device signed in as? Nobody yet: show "Who's using this?"
    let me = null;
    try { me = await GET('/api/me'); } catch (e) { if (e.message !== 'Choose who is using Forkcast' && e.status !== 401) throw e; }
    S.family = (await GET('/api/profiles')).profiles;
    if (!me) { nativeCall('signedOut'); return renderPicker(); }
    nativeCall('setProfile', String(me.id));     // the phone keeps steps, reminders and the widget for this person
    S.profile = await GET('/api/profile');
  } catch (e) {
    $('#app').innerHTML = `<div class="ob"><div class="welcome"><h1>Can't connect</h1><p class="lead">${esc(e.message)}</p><button class="btn" onclick="location.reload()">Try again</button></div></div>`;
    return;
  }
  applyTheme();
  S.day = today();
  if (S.profile.onboarded) await loadDay(S.day);
  render();
  // shortcuts: the home-screen "Scan a meal" shortcut, the widget's + button, reminder notifications
  const go = new URLSearchParams(location.search).get('do');
  if (S.profile.onboarded && go) {
    history.replaceState({ depth: 0 }, '', '/');
    if (go === 'scan') openCamera('food');
    else if (go === 'supps') openNutrients('day');
    else if (go === 'family') { S.tab = 'family'; render(); }
    else if (go === 'weigh') ACT.logWeight();
    else if (go === 'add') ACT.add();
  }
  syncNative();
  // coming back to the app on a new day should show the new day
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && S.profile.onboarded && S.lastSeen && S.lastSeen !== today() && S.day === S.lastSeen && !stack.length) {
      S.day = today(); refresh();
    }
    if (!document.hidden) nativeCall('syncHealth');
    S.lastSeen = today();
  });
  S.lastSeen = today();
}

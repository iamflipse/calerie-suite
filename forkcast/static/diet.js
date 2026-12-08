/* Diet style: how the day's calories are shared between protein, carbs and fat. One per person.
   The styles, their wording and their numbers come from the server (nutrition.py), worked out for this person,
   so the picker can show the grams before anything is saved. Used in onboarding and in Settings. */
'use strict';

const dietOff = (s, k) => (s.track_only || []).includes(k);          // this style has no goal or limit for it
const dietCarbs = s => s.carbs_limit ? `under ${fmt(s.carbs)}g` : `${fmt(s.carbs)}g`;
const gOrNone = n => n ? fmt(n) + 'g' : 'none';

/* one style as a row: name, one plain line, and the grams it would give */
function dietOpt(s, on, act = '') {
  const g = [['Protein', fmt(s.protein) + 'g', 'var(--protein)'], [s.net_carbs ? 'Net carbs' : 'Carbs', dietCarbs(s), 'var(--carbs)'], ['Fat', fmt(s.fat) + 'g', 'var(--fat)']];
  return `<button class="opt diet ${on ? 'on' : ''}" ${act} data-diet="${s.key}"><div><b>${esc(s.label)}</b><small>${esc(s.blurb)}</small>
    <div class="dg">${g.map(([l, v, c]) => `<span><i class="dot" style="background:${c}"></i>${l} <b>${v}</b></span>`).join('')}</div></div></button>`;
}
/* what changes apart from the three big numbers */
function dietNote(s) {
  return `Calories stay at <b>${fmt(s.kcal)}</b>. ` +
    (dietOff(s, 'fiber') && dietOff(s, 'sugar') ? 'No fibre goal and no sugar limit: both are just shown as amounts.' : `Fibre goal ${fmt(s.fiber)} g, sugar limit ${fmt(s.sugar)} g.`) +
    (s.carbs_limit ? ' Carbs are a ceiling to stay under, not a number to reach.' : '') +
    (s.net_carbs ? ' Net carbs are carbs minus fibre, so vegetables cost you little.' : '') +
    (s.key === 'mediterranean' ? ' The saturated fat limit is a little lower, since most of the fat should come from oil, nuts and fish.' : '');
}

/* Settings: pick a style, see the targets it would give next to today's, then save. */
ACT.setDiet = async () => {
  const el = openSheet(`${sheetHead('Diet style')}<div class="body" id="dtbody"><p class="muted" style="text-align:center;padding:30px">Working it out…</p></div>
    <div class="foot dfoot" id="dtfoot"></div>`);
  const d = await POST('/api/plan/styles', {});
  let pick = d.current;
  const draw = () => {
    const s = d.styles.find(x => x.key === pick), same = pick === d.current && !d.custom_targets;
    const body = $('#dtbody', el), keep = body.scrollTop;
    // label, what it would be, what it is now
    const rows = [['Protein', fmt(s.protein) + 'g', fmt(d.targets.protein) + 'g'], [s.net_carbs ? 'Net carbs' : 'Carbs', (s.carbs_limit ? 'max ' : '') + fmt(s.carbs) + 'g', fmt(d.targets.carbs) + 'g'], ['Fat', fmt(s.fat) + 'g', fmt(d.targets.fat) + 'g'],
      ['Fibre', dietOff(s, 'fiber') ? 'none' : gOrNone(s.fiber), gOrNone(d.targets.fiber)], ['Sugar', dietOff(s, 'sugar') ? 'none' : gOrNone(s.sugar), gOrNone(d.targets.sugar)]];
    body.innerHTML = `<p class="note" style="padding:2px 4px 12px">Pick how you like to eat. Your calories do not change, only how they are shared out. The grams are what your daily targets would become.</p>
      ${d.styles.map(x => dietOpt(x, x.key === pick)).join('')}
      <p class="note" style="padding:6px 4px 0"><b>${esc(s.label)}.</b> ${dietNote(s)}</p>
      ${d.custom_targets ? `<div class="callout" style="margin-top:12px">You typed in your own targets. Saving a style replaces them with its numbers.</div>` : ''}`;
    body.scrollTop = keep;
    $('#dtfoot', el).innerHTML = `<div class="dprev">${rows.map(([l, v, was]) => `<div><small>${l}</small><b>${v}</b><em>${v.replace('max ', '') === was ? 'same' : 'now ' + was}</em></div>`).join('')}</div>
      <button class="btn" id="dtsave" ${same ? 'disabled' : ''}>${same ? `You are on ${esc(s.label)}` : `Use ${esc(s.label)}`}</button>`;
  };
  draw();
  el.addEventListener('click', async e => {
    const o = e.target.closest('[data-diet]');
    if (o) { pick = o.dataset.diet; return draw(); }
    if (!e.target.closest('#dtsave')) return;
    const s = d.styles.find(x => x.key === pick);
    if (d.custom_targets && !await confirmPanel('Replace your own targets?',
      `You typed in your own daily targets. Switching to ${s.label} replaces them with the numbers shown. You can still change any of them by hand afterwards.`, 'Replace them', false)) return;
    await closeSheet();
    await saveProfile({ diet: pick, recalculate: true });
    toast(`${s.label}: targets updated`);
  });
};

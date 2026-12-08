/* Family profiles on this device: "Who's using this?", the PIN pad, adding a person, and managing my own profile. */
'use strict';

function renderPicker() {
  const ps = S.family || [];
  document.documentElement.dataset.theme = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  $('#app').innerHTML = `<div class="ob"><div class="welcome" style="justify-content:flex-start;padding-top:7vh">
      <img src="/static/icons/icon-192.png" alt="" style="width:72px;height:72px;border-radius:22px;margin-bottom:22px">
      <h1 style="font-size:32px">Who's using this?</h1>
      <p class="lead" style="margin:6px 0 0">${ps.length ? 'Everyone has their own food log, goals and settings.' : 'Add yourself to get started.'}</p>
      <div class="who">${ps.map(p => `<button class="whob" data-act="pickWho" data-id="${p.id}">${avatar(p, 'xl')}<b>${esc(p.name)}</b>
          <small>${p.has_pin ? icon('lock') + 'PIN' : '&nbsp;'}</small></button>`).join('')}
        <button class="whob" data-act="addWho"><span class="av xl add">${icon('plus')}</span><b>Add person</b><small>&nbsp;</small></button></div>
      <p class="note" style="text-align:center;margin-top:auto">This phone remembers who you are. You can switch person in Settings.</p>
    </div></div>`;
}

async function signInAs(id, pin) {
  await POST('/api/profiles/select', { id, pin });
  location.replace('/');           // start clean as that person
}
ACT.pickWho = async b => {
  const p = S.family.find(x => x.id === Number(b.dataset.id));
  if (!p.has_pin) return signInAs(p.id);
  pinPad(`${p.name}'s PIN`, avatar(p, 'lg'), pin => signInAs(p.id, pin));
};

/* Four digits on big keys. onDone(pin) may throw (wrong PIN): the dots shake and clear. */
function pinPad(title, top, onDone, sub = '') {
  let pin = '';
  const el = openSheet(`<div style="text-align:center;padding-top:4px">${top}<h2 style="margin:12px 0 4px">${esc(title)}</h2>
      <p class="note" id="pinmsg" style="padding:0;min-height:20px">${esc(sub)}</p>
      <div class="pindots" id="pindots"><i></i><i></i><i></i><i></i></div></div>
    <div class="pinpad">${[1, 2, 3, 4, 5, 6, 7, 8, 9].map(n => `<button data-k="${n}">${n}</button>`).join('')}
      <button data-k="x" class="quiet" aria-label="Cancel">Cancel</button><button data-k="0">0</button><button data-k="<" class="quiet" aria-label="Delete">${icon('left')}</button></div>`, { panel: true });
  const dots = () => $$('#pindots i', el).forEach((d, i) => d.classList.toggle('on', i < pin.length));
  $('.pinpad', el).onclick = async e => {
    const b = e.target.closest('[data-k]'); if (!b) return;
    const k = b.dataset.k;
    if (k === 'x') return closeSheet();
    if (k === '<') { pin = pin.slice(0, -1); return dots(); }
    if (pin.length >= 4) return;
    pin += k; dots();
    if (pin.length < 4) return;
    try { await onDone(pin, el); }
    catch (err) {
      $('#pinmsg', el).textContent = err.message || 'Wrong PIN';
      $('#pinmsg', el).style.color = 'var(--danger)';
      $('#pindots', el).classList.add('shake');
      setTimeout(() => { pin = ''; dots(); $('#pindots', el).classList.remove('shake'); }, 450);
    }
  };
  return el;
}

function swatches(colors, sel) {
  return `<div class="swatches">${colors.map(c => `<button data-c="${c}" class="${c === sel ? 'on' : ''}" style="background:${c}" aria-label="Colour"></button>`).join('')}</div>`;
}
ACT.addWho = async () => {
  const meta = await GET('/api/profiles');
  let color = meta.colors[meta.profiles.length % meta.colors.length];
  const el = openSheet(`<h2>Add a person</h2>
    <label class="field"><span>Name</span><input class="inp" id="pwname" maxlength="24" placeholder="Name" autocomplete="off"></label>
    <div class="field"><span>Colour</span>${swatches(meta.colors, color)}</div>
    <label class="field"><span>PIN (optional, 4 digits)</span><input class="inp" id="pwpin" type="password" inputmode="numeric" maxlength="4" placeholder="Leave blank for no PIN" autocomplete="off"></label>
    <p class="note" style="padding:0 4px 12px">With a PIN, nobody else in the family can open this profile. Next comes a few questions to set your targets.</p>
    <button class="btn" id="pwgo">Create profile</button>`, { panel: true });
  setTimeout(() => $('#pwname', el).focus(), 300);
  $('.swatches', el).onclick = e => { const b = e.target.closest('[data-c]'); if (!b) return; color = b.dataset.c; $$('.swatches button', el).forEach(x => x.classList.toggle('on', x === b)); };
  $('#pwgo', el).onclick = async () => {
    const name = $('#pwname', el).value.trim(), pin = $('#pwpin', el).value.trim();
    if (!name) return toast('Type a name');
    if (pin && !/^\d{4}$/.test(pin)) return toast('A PIN is 4 digits');
    try { await POST('/api/profiles', { name, color, pin }); location.replace('/'); } catch (err) { toast(err.message); }
  };
};

/* ---------- my own profile (from Settings) ---------- */
ACT.switchWho = async () => {
  if (!await confirmPanel('Switch person?', `${S.profile.name} is signed out of this phone. ${S.profile.has_pin ? 'Coming back needs the PIN.' : ''}`, 'Switch person', false)) return;
  await POST('/api/signout');
  nativeCall('signedOut');
  location.replace('/');
};
ACT.editWho = async () => {
  const meta = await GET('/api/profiles');
  let color = S.profile.color;
  const el = openSheet(`<h2>Name and colour</h2>
    <label class="field"><span>Name</span><input class="inp" id="pwname" maxlength="24" value="${esc(S.profile.name)}"></label>
    <div class="field"><span>Colour</span>${swatches(meta.colors, color)}</div>
    <button class="btn" id="pwgo">Save</button>`, { panel: true });
  $('.swatches', el).onclick = e => { const b = e.target.closest('[data-c]'); if (!b) return; color = b.dataset.c; $$('.swatches button', el).forEach(x => x.classList.toggle('on', x === b)); };
  $('#pwgo', el).onclick = async () => {
    try {
      await PUT('/api/me', { name: $('#pwname', el).value.trim(), color });
      S.profile = await GET('/api/profile'); S.family = (await GET('/api/profiles')).profiles;
      await closeSheet(); render(); toast('Saved');
    } catch (err) { toast(err.message); }
  };
};
ACT.editPin = () => {
  const has = S.profile.has_pin;
  const done = async msg => { S.profile = await GET('/api/profile'); await closeAllSheets(); render(); toast(msg); };
  const setNew = current => pinPad('Choose a new PIN', avatar(S.profile, 'lg'), async pin => { await PUT('/api/me', { pin, current_pin: current }); await done('PIN set'); }, '4 digits. You will need it to switch back to this profile.');
  if (!has) return setNew('');
  const el = openSheet(`<h2>PIN</h2><p class="muted" style="margin:0 4px 16px">This profile is protected by a PIN.</p>
    <button class="btn" id="pchg">Change PIN</button><button class="btn ghost" id="poff" style="margin-top:10px">Remove PIN</button>`, { panel: true });
  const ask = next => pinPad('Current PIN', avatar(S.profile, 'lg'), async pin => {
    await POST('/api/profiles/select', { id: S.profile.id, pin });      // checks it (and keeps this device signed in)
    await closeSheet(); setTimeout(() => next(pin), 60);
  });
  $('#pchg', el).onclick = async () => { await closeSheet(); setTimeout(() => ask(setNew), 60); };
  $('#poff', el).onclick = async () => { await closeSheet(); setTimeout(() => ask(async pin => { await PUT('/api/me', { pin: '', current_pin: pin }); await done('PIN removed'); }), 60); };
};
ACT.removeWho = () => {
  const p = S.profile;
  const el = openSheet(`${sheetHead('Remove this profile')}
    <div class="body"><div style="text-align:center;margin:8px 0 16px">${avatar(p, 'xl')}</div>
      <div class="callout"><b>${esc(p.name)}'s meals, photos, weight log, supplements and settings are taken out of Forkcast.</b><br>
        A copy of everything is downloaded to this phone first, and the server keeps the removed data in an archive folder rather than destroying it.</div>
      <a class="btn ghost" href="/api/export.zip" download style="text-decoration:none;margin-bottom:16px">${icon('download')}Download my data now</a>
      <label class="field"><span>Type "${esc(p.name)}" to confirm</span><input class="inp" id="rmname" autocomplete="off" autocapitalize="off"></label>
      ${p.has_pin ? `<label class="field"><span>PIN</span><input class="inp" id="rmpin" type="password" inputmode="numeric" maxlength="4" autocomplete="off"></label>` : ''}
    </div>
    <div class="foot"><button class="btn" id="rmgo" style="background:var(--danger);color:#fff">Export and remove ${esc(p.name)}</button></div>`);
  $('#rmgo', el).onclick = async () => {
    const confirm = $('#rmname', el).value.trim();
    if (confirm.toLowerCase() !== p.name.toLowerCase()) return toast(`Type ${p.name} to confirm`);
    try {
      const a = document.createElement('a');          // the export comes down first
      a.href = '/api/export.zip'; a.download = ''; document.body.append(a); a.click(); a.remove();
      await sleep(900);
      await POST('/api/me/remove', { confirm, current_pin: p.has_pin ? $('#rmpin', el).value : undefined });
      nativeCall('signedOut');
      location.replace('/');
    } catch (err) { toast(err.message); }
  };
};

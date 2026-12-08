/* iPhone: automatic steps from Apple Health. A Shortcut on the phone sends the numbers to this
   person's own link a few times a day. This page gives the link and walks through building it. */
'use strict';
const SYNC_NAME = { apple_health: 'Apple Health', healthconnect: 'Health Connect', sensor: "the phone's step sensor" };
/* "2:05 PM", "yesterday 9:10 PM", "Nov 12" */
function niceSync(ts) {
  const d = new Date(ts), day = dstr(d), t = d.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
  return day === today() ? t : day === addDays(today(), -1) ? 'yesterday ' + t : d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
}
function syncLine(st) {
  if (!st.synced) return '';
  const name = SYNC_NAME[st.synced.source] || 'your phone';
  return st.stale ? `Steps sync stopped. Nothing has arrived from ${name} since ${niceSync(st.synced.ts)}.` : `Last synced from ${name}: ${niceSync(st.synced.ts)}`;
}

/* a picture of one Shortcuts action, so the reader can match what is on their screen */
const scCard = (color, glyph, title, rows) => `<div class="sc"><div class="sch"><i style="background:${color}">${glyph}</i>${title}</div>${rows.map(r => `<div class="scr">${r}</div>`).join('')}</div>`;
const tk = t => `<em>${t}</em>`;

ACT.appleHealth = async () => {
  const el = openSheet(`${sheetHead('Connect Apple Health')}<div class="body" id="ahbody"><p class="muted" style="text-align:center;padding:30px">Loading…</p></div>`);
  let h = await GET('/api/health');
  if (!h.token) h = { ...h, token: (await POST('/api/health/token')).token };
  const draw = () => {
    const url = `${location.origin}/api/health/push?token=${h.token}`, last = h.last && h.last.source === 'apple_health' ? h.last : null;
    const stale = last && Date.now() - last.ts > 864e5;
    $('#ahbody', el).innerHTML = `
      <div class="card ahstat"><span class="tag ${last && !stale ? 'usda' : stale ? 'ai' : ''}">${last ? (stale ? 'Stopped' : icon('check') + 'Connected') : 'Not set up yet'}</span>
        <button class="btn sm soft" data-ah="check">Check</button>
        <p>${last ? `Last synced ${niceSync(last.ts)}${stale ? '. Check that Tailscale is connected on the iPhone.' : ''}` : 'Nothing has arrived from an iPhone yet.'}</p></div>
      <p class="note" style="padding:12px 4px 0">Your iPhone sends your steps to Forkcast by itself, a few times a day. You set it up once, in about five minutes, with the Shortcuts app that comes with the iPhone. After that there is nothing to do.</p>

      <div class="section"><h3>Your personal link</h3></div>
      <div class="card"><div class="urlbox" id="ahurl">${esc(url)}</div>
        <button class="btn" data-ah="copy" style="margin-top:12px">${icon('copy')}Copy link</button>
        <div class="qr" id="ahqr"></div>
        <p class="note" style="text-align:center;padding-top:8px">Reading this on another screen? Point the iPhone camera at the code, press and hold the yellow link, and choose Copy.</p>
        <div class="rowbtns" style="margin-bottom:0"><button class="btn soft" data-ah="new">New link</button><button class="btn soft" data-ah="off">Turn off</button></div></div>
      <p class="note">The link only lets a phone put steps into <b>${esc(S.profile.name)}'s</b> profile. It cannot read anything, and it is separate from your PIN. If it ever gets out, tap New link: the old one stops working.</p>

      <div class="section"><h3>1 · Build the shortcut</h3><span class="link">once</span></div>
      <ol class="howto">
        <li>Open the <b>Shortcuts</b> app. Tap <b>+</b> at the top right. Tap the name at the top, choose <b>Rename</b>, and call it <b>Forkcast Steps</b>.</li>
        <li>Tap <b>Search Actions</b>, type <b>Find Health Samples</b> and tap it. Then make it look like this:
          ${scCard('#FF375F', '♥', 'Find Health Samples where', [`Type ${tk('is')} ${tk('Steps')}`, `Start Date ${tk('is in the last')} ${tk('7')} ${tk('days')}`, `Sort by ${tk('Start Date')}`, `Order ${tk('Oldest First')}`, `Group By ${tk('Day')}`])}
          <ul><li>Tap <b>Type</b> and choose <b>Steps</b>.</li><li>Tap <b>Add Filter</b>, pick <b>Start Date</b>, tap <b>is today</b> and change it to <b>is in the last</b>, then set <b>7 days</b>.</li>
            <li>Set <b>Sort by</b> to <b>Start Date</b> and <b>Order</b> to <b>Oldest First</b>.</li>
            <li>Tap the small arrow to show more, and set <b>Group By</b> to <b>Day</b>. If you cannot find Group By, skip it: it still works.</li></ul></li>
        <li>Tap <b>Search Actions</b> again, type <b>Get Contents of URL</b> and tap it. Then:
          ${scCard('#30D158', '↓', `Get contents of ${tk('your link')}`, [`Method ${tk('POST')}`, `Request Body ${tk('JSON')}`, `steps &nbsp;${tk('Health Samples · Value')}`, `dates &nbsp;${tk('Health Samples · Start Date')}`])}
          <ul><li>Tap <b>URL</b> and paste your link (press and hold, <b>Paste</b>).</li>
            <li>Tap the small arrow to show more. Set <b>Method</b> to <b>POST</b> and <b>Request Body</b> to <b>JSON</b>.</li>
            <li>Tap <b>Add new field</b>, choose <b>Text</b>. For the name type <b>steps</b>. Tap the value box, then tap <b>Health Samples</b> in the row above the keyboard. Tap the blue Health Samples bubble you just added and choose <b>Value</b>.</li>
            <li>Tap <b>Add new field</b> → <b>Text</b> again. Name it <b>dates</b>, pick <b>Health Samples</b> the same way, tap the bubble and choose <b>Start Date</b>.</li></ul></li>
        <li>Tap the <b>▶ play button</b> at the bottom. The iPhone asks two things the first time: allow access to <b>Health</b> (turn on <b>Steps</b>, tap Allow), and allow it to connect to your Forkcast address (tap <b>Allow</b>, or <b>Always Allow</b>). It should finish with “Saved 7 days for ${esc(S.profile.name)}”. Tap <b>Done</b>.</li>
      </ol>
      <button class="btn soft" data-ah="check" style="margin-bottom:6px">Check that it arrived</button>

      <div class="section"><h3>2 · Make it run by itself</h3><span class="link">once</span></div>
      <ol class="howto" start="5">
        <li>In Shortcuts, tap <b>Automation</b> at the bottom, then <b>+</b>. Choose <b>Time of Day</b>, set <b>9:00 AM</b> and <b>Daily</b>.
          ${scCard('#FF9F0A', '◷', 'Time of Day', [`${tk('9:00 AM')} &nbsp;${tk('Daily')}`, `${tk('Run Immediately')} &nbsp;Notify When Run ${tk('off')}`, `Do &nbsp;${tk('Forkcast Steps')}`])}
          Choose <b>Run Immediately</b> (not “Run After Confirmation”) and leave <b>Notify When Run</b> off. Tap <b>Next</b> and pick <b>Forkcast Steps</b>.</li>
        <li>Do the same three more times, for <b>1:00 PM</b>, <b>6:00 PM</b> and <b>10:00 PM</b>.</li>
      </ol>
      <div class="callout"><b>Good to know.</b> The iPhone keeps Health data locked while the screen is locked, so a run that lands while it is locked is skipped. The next run catches up, because each one sends the last 7 days.
        For steps that are always fresh, add one more automation: <b>App</b> → pick an app you open every day (Messages, for example) → <b>Is Opened</b> → <b>Run Immediately</b>.</div>

      <div class="section"><h3>3 · Keep Tailscale on</h3></div>
      <ol class="howto" start="7"><li>Open the <b>Tailscale</b> app, tap the gear for <b>Settings</b>, open <b>VPN On Demand</b> and turn it on. The iPhone then reconnects by itself. Without Tailscale connected, the steps cannot reach home.</li></ol>

      <details class="card" style="margin-top:14px"><summary style="font-weight:700">Optional: active calories and weight too</summary>
        <p class="note" style="padding:10px 0 0"><b>Active calories:</b> add a second <b>Find Health Samples</b> above “Get Contents of URL”, set up the same but with Type <b>Active Energy</b>. In the URL action add two more Text fields: <b>active</b> → that action's Health Samples → <b>Value</b>, and <b>active_dates</b> → <b>Start Date</b>.<br><br>
        <b>Weight:</b> add a <b>Find Health Samples</b> with Type <b>Weight</b>, Sort by Start Date, Order <b>Latest First</b>, Limit <b>1</b>. Add Text fields <b>weight</b> → <b>Value</b> and <b>weight_date</b> → <b>Start Date</b>. A weight you typed into Forkcast for the same day is kept.</p></details>
      <p class="note" style="text-align:center">These steps follow iOS 17 and 18; the wording can differ a little on other versions. There is no one-tap import: a ready-made shortcut file has to be signed on a Mac, so it is built by hand, once.</p>`;
    try {
      const q = qrcode(0, 'M'); q.addData(url); q.make();
      $('#ahqr', el).innerHTML = q.createSvgTag({ cellSize: 4, margin: 2, scalable: true });
    } catch (e) { $('#ahqr', el).textContent = ''; }
  };
  const need = () => window.qrcode ? Promise.resolve() : new Promise(res => { const s = document.createElement('script'); s.src = '/static/vendor/qrcode.js'; s.onload = res; s.onerror = res; document.head.append(s); });
  await need();
  draw();
  el.addEventListener('click', async e => {
    const b = e.target.closest('[data-ah]'); if (!b) return;
    const a = b.dataset.ah;
    try {
      if (a === 'copy') {
        const url = $('#ahurl', el).textContent;
        try { await navigator.clipboard.writeText(url); toast('Link copied'); }
        catch (err) { const r = document.createRange(); r.selectNodeContents($('#ahurl', el)); const s = getSelection(); s.removeAllRanges(); s.addRange(r); toast('Press and hold the link, then Copy'); }
      } else if (a === 'check') {
        h = { ...h, last: (await GET('/api/health')).last }; draw();
        toast(h.last && h.last.source === 'apple_health' ? 'Got it: last synced ' + niceSync(h.last.ts) : 'Nothing has arrived yet');
      } else if (a === 'new') {
        if (!await confirmPanel('Make a new link?', 'The current link stops working straight away. You will need to paste the new one into the shortcut.', 'New link', false)) return;
        h = { ...h, token: (await POST('/api/health/token')).token }; draw(); toast('New link ready');
      } else if (a === 'off') {
        if (!await confirmPanel('Turn Apple Health sync off?', 'The link stops working and the shortcut can no longer send steps. Steps already saved stay.', 'Turn off')) return;
        await DEL('/api/health/token'); await closeSheet(); toast('Apple Health sync is off');
      }
    } catch (err) { toast(err.message); }
  });
};

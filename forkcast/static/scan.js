/* Capture: live camera (food + barcode), photo upload, text description, and the "analysing" screen. */
'use strict';
const CAM = { stream: null, mode: 'food', el: null, scanT: null, busy: false, torch: false, reader: null };

function openCamera(mode) {
  CAM.mode = mode; CAM.busy = false; CAM.torch = false;
  const el = CAM.el = openSheet(`
    <video autoplay playsinline muted></video>
    <div class="head"><button class="iconbtn" data-act="close" aria-label="Close">${icon('x')}</button><h2></h2>
      <button class="iconbtn" id="torch" data-act="torch" aria-label="Flash" style="visibility:hidden">${icon('bolt')}</button></div>
    <div class="hint" id="camhint"></div>
    <div class="frame" id="camframe"><i></i><i></i><i></i><i></i></div>
    <div class="ctl">
      <div id="bcmanual" style="display:none;max-width:340px;margin:0 auto 16px"><div style="display:flex;gap:8px">
        <input class="inp" id="bccode" inputmode="numeric" placeholder="Or type the barcode number" style="height:48px;font-size:15px">
        <button class="btn sm" data-act="bcGo" style="background:#fff;color:#000;height:48px">Go</button></div></div>
      <div class="modes"><button data-act="camMode" data-m="food">${icon('camera')}Food</button><button data-act="camMode" data-m="barcode">${icon('barcode')}Barcode</button><button data-act="camMode" data-m="label">${icon('tag')}Label</button></div>
      <div class="shoot"><button class="side" data-act="pickPhoto" aria-label="Choose from library">${icon('image')}</button>
        <button class="shutter" data-act="shoot" aria-label="Take photo"><i></i></button><span class="side" style="visibility:hidden"></span></div>
    </div>
    <input type="file" id="pick" accept="image/*" hidden><input type="file" id="snap" accept="image/*" capture="environment" hidden>
    <div class="fallback" id="camfb" style="display:none"><h2 style="font-size:24px;font-weight:800">Camera not available</h2><p id="camfbmsg"></p>
      <button class="btn" data-act="snapPhoto">${icon('camera')}Take a photo</button>
      <button class="btn ghost" data-act="pickPhoto">${icon('image')}Choose from library</button>
      <button class="btn ghost" data-act="close" style="border:0">Cancel</button></div>`,
    { cls: 'cam', onClose: stopCamera });
  $('#pick', el).onchange = $('#snap', el).onchange = async e => {
    const f = e.target.files[0]; e.target.value = '';
    if (!f) return;
    try { const label = CAM.mode === 'label', url = await fileToDataUrl(f, label ? 1600 : 1280); await closeSheet(); setTimeout(() => openAnalyzing({ image: url, label }), 40); }
    catch (err) { toast('Could not read that photo'); }
  };
  camSetMode(mode);
  startCamera();
  if (mode !== 'barcode') POST('/api/ai/warm').catch(() => {});
}

async function startCamera() {
  const el = CAM.el, v = $('video', el);
  try {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw new Error('This browser has no camera access here.');
    CAM.stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } } });
    if (CAM.el !== el || !stack.some(s => s.el === el)) return stopCamera();   // closed while the permission prompt was up
    v.srcObject = CAM.stream;
    await v.play().catch(() => {});
    const tr = CAM.stream.getVideoTracks()[0], caps = tr.getCapabilities ? tr.getCapabilities() : {};
    if (caps.torch) $('#torch', el).style.visibility = 'visible';
    if (CAM.mode === 'barcode') scanLoop();
  } catch (e) {
    const denied = e && (e.name === 'NotAllowedError' || e.name === 'SecurityError');
    $('#camfbmsg', el).textContent = denied ? 'Camera permission was not given. You can still take a photo or pick one.' : 'You can still take a photo with the phone camera, or pick one.';
    $('#camfb', el).style.display = 'flex';
  }
}
function stopCamera() {
  clearTimeout(CAM.scanT);
  if (CAM.stream) CAM.stream.getTracks().forEach(t => t.stop());
  CAM.stream = null;
}
function camSetMode(m) {
  CAM.mode = m;
  const el = CAM.el, bar = m === 'barcode';
  $$('.modes button', el).forEach(b => b.classList.toggle('on', b.dataset.m === m));
  $('#camframe', el).classList.toggle('bc', bar);
  $('#camframe', el).classList.toggle('lb', m === 'label');
  $('#camhint', el).textContent = bar ? 'Point at the barcode on the package' : m === 'label' ? 'Fill the frame with the Nutrition Facts panel' : 'Fit the whole plate in the frame';
  $('.shutter', el).style.visibility = bar ? 'hidden' : 'visible';
  $('#bcmanual', el).style.display = bar ? 'block' : 'none';
  clearTimeout(CAM.scanT);
  if (bar && CAM.stream) scanLoop();
}
ACT.camMode = b => camSetMode(b.dataset.m);
ACT.pickPhoto = () => $('#pick', CAM.el).click();
ACT.snapPhoto = () => $('#snap', CAM.el).click();
ACT.torch = async b => {
  CAM.torch = !CAM.torch;
  try { await CAM.stream.getVideoTracks()[0].applyConstraints({ advanced: [{ torch: CAM.torch }] }); b.classList.toggle('on', CAM.torch); } catch (e) { toast('No flash on this camera'); }
};
ACT.shoot = async () => {
  const v = $('video', CAM.el);
  if (!v.videoWidth) return toast('Camera is still starting');
  const label = CAM.mode === 'label';
  const url = drawToDataUrl(v, v.videoWidth, v.videoHeight, label ? 1600 : 1280);
  await closeSheet();
  setTimeout(() => openAnalyzing({ image: url, label }), 40);
};

function drawToDataUrl(src, w, h, max = 1280) {
  const k = Math.min(1, max / Math.max(w, h)), c = document.createElement('canvas');
  c.width = Math.round(w * k); c.height = Math.round(h * k);
  c.getContext('2d').drawImage(src, 0, 0, c.width, c.height);
  return c.toDataURL('image/jpeg', 0.86);
}
async function fileToDataUrl(file, max = 1280) {
  try {
    const bm = await createImageBitmap(file, { imageOrientation: 'from-image' });
    const url = drawToDataUrl(bm, bm.width, bm.height, max); bm.close && bm.close();
    return url;
  } catch (e) {
    return await new Promise((res, rej) => {
      const img = new Image(), u = URL.createObjectURL(file);
      img.onload = () => { res(drawToDataUrl(img, img.naturalWidth, img.naturalHeight, max)); URL.revokeObjectURL(u); };
      img.onerror = rej; img.src = u;
    });
  }
}

/* ---------- barcode ---------- */
async function scanLoop() {
  const v = $('video', CAM.el);
  let detect = null;
  if ('BarcodeDetector' in window) {
    try {
      const bd = new BarcodeDetector({ formats: ['ean_13', 'ean_8', 'upc_a', 'upc_e'] });
      detect = async () => { const r = await bd.detect(v); return r.length ? r[0].rawValue : null; };
    } catch (e) { /* fall through to the bundled reader */ }
  }
  if (!detect) {
    try {
      if (!window.ZXing) await new Promise((res, rej) => { const s = document.createElement('script'); s.src = '/static/vendor/zxing.min.js'; s.onload = res; s.onerror = rej; document.head.append(s); });
      CAM.reader = CAM.reader || new ZXing.BrowserMultiFormatReader();
      detect = async () => { try { return CAM.reader.decode(v).getText(); } catch (e) { return null; } };
    } catch (e) { $('#camhint', CAM.el).textContent = 'Live scanning is not available here. Type the number below.'; return; }
  }
  const tick = async () => {
    if (CAM.mode !== 'barcode' || !CAM.stream || CAM.busy) return;
    let code = null;
    try { if (v.videoWidth) code = await detect(); } catch (e) { /* keep trying */ }
    if (code && /^\d{6,14}$/.test(code)) return barcodeFound(code);
    CAM.scanT = setTimeout(tick, 220);
  };
  tick();
}
ACT.bcGo = () => {
  const code = $('#bccode', CAM.el).value.replace(/\D/g, '');
  if (code.length < 6) return toast('Type the digits under the barcode');
  barcodeFound(code);
};
async function barcodeFound(code) {
  if (CAM.busy) return;
  CAM.busy = true;
  if (navigator.vibrate) navigator.vibrate(40);
  $('#camhint', CAM.el).textContent = 'Found ' + code + '. Looking it up…';
  try {
    const p = await GET('/api/barcode/' + code);
    if (!p.has_nutrition) throw new Error('That product has no nutrition numbers in Open Food Facts.');
    const item = itemFromFood({ description: p.name, dataset: p.dataset || 'Open Food Facts', kcal: p.kcal, protein: p.protein, carbs: p.carbs, fat: p.fat,
      fiber: p.fiber, sugar: p.sugar, sodium: p.sodium, micro: p.micro || null, liquid: p.liquid, g_per_ml: p.liquid ? 1 : null,
      portions: [{ label: p.serving || '1 serving', grams: p.grams }] }, 'barcode');
    await closeSheet();
    setTimeout(() => openEditor(newMeal('barcode', [item], p.name)), 40);
  } catch (e) {
    toast(e.message, 3500);
    $('#camhint', CAM.el).textContent = 'Point at the barcode on the package';
    setTimeout(() => { CAM.busy = false; if (CAM.stream && CAM.mode === 'barcode') scanLoop(); }, 1800);
  }
}

/* ---------- describe a meal ---------- */
function openTextLog() {
  const el = openSheet(`${sheetHead('Describe your meal')}
    <div class="body"><p class="muted" style="margin:4px 4px 14px">Say what you ate, with amounts if you know them. The AI splits it into foods and looks each one up in the USDA database.</p>
      <textarea class="inp" id="tx" placeholder="2 eggs and toast with butter" maxlength="600"></textarea>
      <div class="portions" style="margin-top:12px">${['2 eggs and toast', 'chicken burrito bowl with rice and beans', 'greek yogurt with berries and honey', 'latte and a croissant'].map(x => `<button data-eg="${esc(x)}">${esc(x)}</button>`).join('')}</div></div>
    <div class="foot"><button class="btn" id="txgo">${icon('spark')}Work it out</button></div>`);
  const tx = $('#tx', el);
  setTimeout(() => tx.focus(), 300);
  $('.portions', el).onclick = e => { const b = e.target.closest('[data-eg]'); if (b) { tx.value = b.dataset.eg; tx.focus(); } };
  $('#txgo', el).onclick = async () => {
    const text = tx.value.trim();
    if (text.length < 2) return toast('Type what you ate first');
    await closeSheet();
    setTimeout(() => openAnalyzing({ text }), 40);
  };
  POST('/api/ai/warm').catch(() => {});
}

/* ---------- analysing ---------- */
function openAnalyzing(job) {
  // job: {image} new photo | {image, label} nutrition label | {text} | {photo, hint, meal} re-check of a stored photo
  let alive = true, timer;
  const src = job.image || (job.photo ? '/photos/' + job.photo : null);
  const el = openSheet(`${sheetHead(job.hint ? 'Checking again' : job.label ? 'Reading the label' : 'Working it out')}
    <div class="body">${src ? `<div class="scan"><img src="${src}" alt=""></div>` : `<div class="scan text">“${esc(job.text)}”</div>`}
      <div class="steps" id="steps">
        <div><i></i>${job.label ? 'Finding the nutrition panel' : src ? 'Looking at the photo' : 'Reading your description'}</div>
        <div><i></i>${job.label ? 'Reading the numbers' : 'Estimating portions'}</div>
        <div><i></i>${job.label ? 'Checking they add up' : 'Matching foods to the USDA database'}</div></div>
      <p class="note" id="anote" style="text-align:center;margin-top:18px">Runs on your own machine. Usually ${job.label ? '5–15' : '15–30'} seconds.</p>
      <div id="aerr"></div></div>`, { onClose: () => { alive = false; clearInterval(timer); } });
  const steps = $$('#steps div', el), t0 = Date.now();
  const setStep = n => steps.forEach((s, i) => { s.className = i < n ? 'done' : i === n ? 'on' : ''; });
  const run = async () => {
    $('#aerr', el).innerHTML = ''; setStep(0);
    const tStart = Date.now();
    clearInterval(timer);
    timer = setInterval(() => { const s = (Date.now() - tStart) / 1000, k = job.label ? 0.4 : 1; setStep(s < 5 * k ? 0 : s < 12 * k ? 1 : 2); }, 500);
    try {
      const waitNote = n => {      // someone else's photo is being worked on: say so, and hold the progress steps
        if (!alive) return;
        if (n > 0) { waited = true; clearInterval(timer); setStep(-1); $('#anote', el).innerHTML = `<b>${waitText(n)}</b>`; }
        else if (waited) { waited = false; $('#anote', el).textContent = 'Your turn. Working on it now.'; const t1 = Date.now(); setStep(0);
          timer = setInterval(() => { const s = (Date.now() - t1) / 1000, k = job.label ? 0.4 : 1; setStep(s < 5 * k ? 0 : s < 12 * k ? 1 : 2); }, 500); }
      };
      let waited = false;
      if (job.label) {
        const r = await aiCall('/api/analyze/label', { image: job.image }, waitNote);
        clearInterval(timer);
        if (!alive) return;
        setStep(3);
        const name = [r.brand, r.name].filter(Boolean).join(' ') || 'Packaged food';
        const item = { name, brand: r.brand || '', portion: r.serving_label || '1 serving', grams: r.grams || 0, qty: 1, kcal: r.kcal, protein: r.protein,
          carbs: r.carbs, fat: r.fat, fiber: r.fiber, sugar: r.sugar, sodium: r.sodium, micro: r.micro || null, confidence: null, source: 'label', method: '', match: null, ai: null };
        const meal = newMeal('label', [item], name);
        meal.photo = r.photo;
        meal._label = { per_container: r.servings_per_container, notes: r.notes, model: r.model, ms: r.ms, keep: true, named: !!r.name };
        await closeSheet();
        setTimeout(() => openEditor(meal), 40);
        return;
      }
      const res = job.text ? await aiCall('/api/analyze/text', { text: job.text }, waitNote)
        : await aiCall('/api/analyze/photo', job.image ? { image: job.image } : { photo: job.photo, hint: job.hint }, waitNote);
      clearInterval(timer);
      if (!alive) return;
      if (res.empty) throw new Error(job.text ? "I couldn't find any food in that description." : "I couldn't see any food in that photo.");
      if (job.meal && job.meal._label) delete job.meal._label;
      setStep(3);
      const meal = job.meal || newMeal(job.text ? 'text' : 'photo', [], '');
      meal.items = res.items; meal.name = res.name || meal.name; meal.health = res.health_score;
      if (res.photo) meal.photo = res.photo;
      meal._ai = { model: res.model, ms: res.ms, notes: res.notes };
      await closeSheet();
      setTimeout(() => openEditor(meal, { fresh: !job.meal || !job.meal.id }), 40);
    } catch (e) {
      clearInterval(timer);
      if (!alive) return;
      steps.forEach(s => s.className = '');
      $('#anote', el).textContent = '';
      $('#aerr', el).innerHTML = `<div class="callout" style="margin-top:18px">${esc(e.message)}</div>
        <button class="btn" id="aretry">Try again</button>
        <button class="btn ghost" id="amanual" style="margin-top:10px">Enter it by hand</button>`;
      $('#aretry', el).onclick = run;
      $('#amanual', el).onclick = async () => { await closeSheet(); setTimeout(() => ACT.goSearch(), 40); };
    }
  };
  run();
}

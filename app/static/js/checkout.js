/* DalaCarbon AI — төлем терезесі (ДЕМО). Карта нөмірі мен CVV осы бетте ғана тексеріледі;
   серверге тек карта түрі мен соңғы 4 саны жіберіледі. Соманы сервер есептейді (/dashboard/billing/quote). */
(() => {
  'use strict';

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const dlg = $('#checkout');
  if (!dlg) return;

  const form = $('#co-form', dlg);
  const card = $('[data-co-card]', dlg);
  const num = $('[data-co-number]', dlg);
  const exp = $('[data-co-exp-input]', dlg);
  const cvv = $('[data-co-cvv-input]', dlg);
  const holder = $('input[name="holder"]', dlg);
  const promo = $('input[name="promo"]', dlg);
  const payBtn = $('[data-co-pay]', dlg);
  const sum = $('[data-co-sum]', dlg);
  const result = $('[data-co-result]', dlg);
  const BRAND_LABEL = { visa: 'VISA', mastercard: 'Mastercard', unionpay: 'UnionPay' };
  const locked = dlg.hasAttribute('data-locked'); // тегін кезең біткен: терезе жабылмайды
  const titleEl = $('[data-co-title]', dlg), subEl = $('[data-co-sub]', dlg);
  const initialTitle = titleEl.textContent, initialSub = subEl.textContent;
  const reduce = () => document.documentElement.classList.contains('no-motion') || matchMedia('(prefers-reduced-motion: reduce)').matches;

  const money = (n) => Math.round(n).toLocaleString('ru-RU').replace(/\s/g, ' ') + ' ₸';
  let quote = null;
  let appliedPromo = '';
  let manualFlip = false;
  let busy = false;

  /* ── Карта: нөмір, түр, Luhn ── */
  const digits = (s) => s.replace(/\D/g, '');
  function brandOf(d) {
    if (/^4/.test(d)) return 'visa';
    if (/^(5[1-5]|2(2[2-9][1-9]|2[3-9]\d|[3-6]\d\d|7[01]\d|720))/.test(d)) return 'mastercard';
    if (/^62/.test(d)) return 'unionpay';
    return '';
  }
  function luhn(d) {
    let s = 0;
    for (let i = 0; i < d.length; i++) {
      let x = +d[d.length - 1 - i];
      if (i % 2) { x *= 2; if (x > 9) x -= 9; }
      s += x;
    }
    return d.length >= 13 && s % 10 === 0;
  }
  function expOk(v) {
    const m = v.match(/^(\d{2})\/(\d{2})$/);
    if (!m) return false;
    const mm = +m[1], yy = 2000 + +m[2];
    if (mm < 1 || mm > 12) return false;
    const now = new Date();
    const end = new Date(yy, mm, 0, 23, 59);
    return end >= now && yy <= now.getFullYear() + 15;
  }

  function renderCard() {
    const d = digits(num.value).slice(0, 19);
    const brand = brandOf(d);
    const padded = (d + '•'.repeat(Math.max(0, 16 - d.length))).slice(0, Math.max(16, d.length));
    $('[data-co-num]', card).textContent = padded.replace(/(.{4})(?=.)/g, '$1 ');
    $('[data-co-brand]', card).dataset.brand = brand;
    $('[data-co-brand-tag]', dlg).textContent = BRAND_LABEL[brand] || '';
    $('[data-co-holder]', card).textContent = holder.value.trim() || 'АТЫ-ЖӨНІ';
    $('[data-co-exp]', card).textContent = exp.value || 'АА/ЖЖ';
    $('[data-co-cvv]', card).textContent = cvv.value ? '•'.repeat(cvv.value.length) : '•••';
  }

  num.addEventListener('input', () => {
    const d = digits(num.value).slice(0, 19);
    num.value = d.replace(/(\d{4})(?=\d)/g, '$1 ');
    clearErr('card_number');
    renderCard();
    updatePay();
  });
  exp.addEventListener('input', (e) => {
    let d = digits(exp.value).slice(0, 4);
    if (d.length === 1 && +d > 1) d = '0' + d;
    exp.value = d.length > 2 || (d.length === 2 && e.inputType !== 'deleteContentBackward') ? d.slice(0, 2) + '/' + d.slice(2) : d;
    clearErr('exp');
    renderCard();
    updatePay();
  });
  cvv.addEventListener('input', () => { cvv.value = digits(cvv.value).slice(0, 3); clearErr('cvv'); renderCard(); updatePay(); });
  holder.addEventListener('input', () => { clearErr('holder'); renderCard(); updatePay(); });
  cvv.addEventListener('focus', () => card.classList.add('is-flipped'));
  cvv.addEventListener('blur', () => { if (!manualFlip) card.classList.remove('is-flipped'); });
  $('[data-co-flip]', dlg).addEventListener('click', () => { manualFlip = !card.classList.contains('is-flipped'); card.classList.toggle('is-flipped'); });

  /* Түс таңдау */
  $$('.co__swatch', dlg).forEach((b) => b.addEventListener('click', () => {
    $$('.co__swatch', dlg).forEach((x) => { x.classList.toggle('is-active', x === b); x.setAttribute('aria-checked', x === b ? 'true' : 'false'); });
    card.dataset.skin = b.dataset.skin;
  }));

  /* Тышқанмен еңкейту және жарқыл */
  const stage = $('.co__stage', dlg);
  stage.addEventListener('pointermove', (e) => {
    if (reduce()) return;
    const r = card.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
    card.style.setProperty('--tx', ((x - 0.5) * 14).toFixed(2) + 'deg');
    card.style.setProperty('--ty', ((0.5 - y) * 10).toFixed(2) + 'deg');
    card.style.setProperty('--mx', (x * 100).toFixed(1) + '%');
    card.style.setProperty('--my', (y * 100).toFixed(1) + '%');
  });
  stage.addEventListener('pointerleave', () => { ['--tx', '--ty'].forEach((p) => card.style.setProperty(p, '0deg')); });

  /* ── Тапсырыс есебі (серверден) ── */
  const errEl = (k) => $(`[data-co-err="${k}"]`, dlg);
  function setErr(k, msg) {
    const el = errEl(k);
    if (el) el.textContent = msg || '';
    el?.closest('.co-f')?.classList.toggle('is-invalid', !!msg);
  }
  function clearErr(k) { setErr(k, ''); }

  let quoteTimer = 0;
  let quoteSeq = 0;
  function params(withPromo) {
    const fd = new FormData(form);
    const p = new URLSearchParams();
    p.set('period', fd.get('period') || '');
    if (withPromo) p.set('promo', withPromo);
    return p;
  }
  async function loadQuote(promoCode = appliedPromo) {
    const seq = ++quoteSeq;
    sum.classList.add('is-loading');
    try {
      const res = await fetch(form.dataset.quote + '?' + params(promoCode), { headers: { Accept: 'application/json' } });
      const body = await res.json();
      if (seq !== quoteSeq) return;
      if (!res.ok || !body.ok) {
        if (body.errors?.promo) {
          setErr('promo', body.errors.promo);
          appliedPromo = '';
          $('.co-promo', dlg).classList.remove('is-applied');
          return loadQuote('');
        }
        throw new Error(body.error);
      }
      quote = body.quote;
      appliedPromo = quote.promo || '';
      renderQuote();
    } catch {
      showError('Есепті жүктеу мүмкін болмады. Бетті жаңартыңыз.');
    } finally {
      if (seq === quoteSeq) sum.classList.remove('is-loading');
    }
  }
  function renderQuote() {
    $('[data-co-subtotal]', dlg).textContent = money(quote.subtotal);
    $('[data-co-discount-row]', dlg).hidden = !quote.discount;
    $('[data-co-discount]', dlg).textContent = '−' + money(quote.discount);
    $('[data-co-promo-code]', dlg).textContent = quote.promo ? `(${quote.promo})` : '';
    $('[data-co-total]', dlg).textContent = money(quote.total);
    $('.co-promo', dlg).classList.toggle('is-applied', !!quote.promo);
    $('[data-co-pay-label]', dlg).textContent = 'Төлеу ' + money(quote.total);
    updatePay();
  }
  const requote = () => { clearTimeout(quoteTimer); quoteTimer = setTimeout(() => loadQuote(), 120); };
  form.addEventListener('change', (e) => { if (e.target.matches('input[name="period"]')) requote(); });

  /* Қосымша қызметтер саны */
  $$('.co-step', dlg).forEach((st) => {
    const input = $('input', st);
    const max = +st.dataset.max;
    const sync = () => {
      $('[data-step="-1"]', st).disabled = +input.value <= 0;
      $('[data-step="1"]', st).disabled = +input.value >= max;
    };
    st.addEventListener('click', (e) => {
      const b = e.target.closest('[data-step]');
      if (!b) return;
      input.value = Math.min(max, Math.max(0, +input.value + +b.dataset.step));
      sync();
      requote();
    });
    sync();
  });

  /* Промокод */
  function applyPromo() {
    const code = promo.value.trim().toUpperCase();
    clearErr('promo');
    if (!code) { appliedPromo = ''; return loadQuote(''); }
    loadQuote(code);
  }
  $('[data-co-promo]', dlg).addEventListener('click', applyPromo);
  promo.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); applyPromo(); } });
  promo.addEventListener('input', () => { clearErr('promo'); if (promo.value.trim().toUpperCase() !== appliedPromo) $('.co-promo', dlg).classList.remove('is-applied'); });

  /* ── Тексеру және төлеу ── */
  function validate(show) {
    const d = digits(num.value);
    const checks = {
      holder: /^[A-Za-zА-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі .'-]{2,60}$/.test(holder.value.trim()) ? '' : 'Карта иесінің атын жазыңыз',
      card_number: !brandOf(d) ? 'Visa, Mastercard немесе UnionPay картасы керек' : (!luhn(d) ? 'Карта нөмірі қате' : ''),
      exp: expOk(exp.value) ? '' : 'Мерзімі қате немесе өтіп кеткен',
      cvv: /^\d{3}$/.test(cvv.value) ? '' : '3 сан',
    };
    if (show) Object.entries(checks).forEach(([k, m]) => setErr(k, m));
    return Object.values(checks).every((m) => !m);
  }
  function updatePay() {
    const filled = holder.value.trim() && digits(num.value).length >= 13 && exp.value.length === 5 && cvv.value.length === 3;
    payBtn.disabled = busy || !quote || !filled;
  }
  function showError(msg) {
    const el = $('[data-co-error]', dlg);
    el.textContent = msg || '';
    el.hidden = !msg;
  }

  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  function setStep(state) {
    const pay = $('[data-co-step="pay"]', dlg), done = $('[data-co-step="done"]', dlg);
    pay.classList.toggle('is-active', state === 'pay');
    pay.classList.toggle('is-done', state === 'done');
    done.classList.toggle('is-active', state === 'done');
  }

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (busy) return;
    showError('');
    if (!validate(true) || !quote) return;
    busy = true;
    updatePay();
    dlg.dataset.lock = '1';            // өңделіп жатқанда терезе жабылмайды

    // Картаның көшірмесін ортаға «ұшырамыз» (FLIP).
    card.classList.remove('is-flipped');
    const from = card.getBoundingClientRect();
    const clone = card.cloneNode(true);
    clone.classList.remove('is-flipped');
    clone.style.cssText = '';
    const slot = $('[data-co-result-card]', dlg);
    slot.replaceChildren(clone);
    $('[data-co-status]', dlg).textContent = 'Төлем өңделуде…';
    $('[data-co-status-sub]', dlg).textContent = 'Банкпен қауіпсіз байланыс орнатылуда';
    $('[data-co-receipt]', dlg).hidden = true;
    $('[data-co-actions]', dlg).hidden = true;
    result.hidden = false;
    dlg.classList.add('is-processing');
    titleEl.textContent = 'Төлемді қорғап жатырмыз';
    subEl.textContent = 'Бетті жаппаңыз — бұл бірнеше секунд алады';
    if (!reduce()) {
      const to = clone.getBoundingClientRect();
      clone.animate([
        { transform: `translate(${from.left - to.left}px, ${from.top - to.top}px) scale(${from.width / to.width})` },
        { transform: 'none' },
      ], { duration: 700, easing: 'cubic-bezier(.22, 1, .36, 1)' });
    }

    const d = digits(num.value);
    const fd = new FormData(form);           // нөмір мен CVV өрістерінің name-і жоқ — бұл жерге кірмейді
    fd.set('promo', appliedPromo);
    fd.set('card_brand', brandOf(d));
    fd.set('card_last4', d.slice(-4));
    fd.set('expected_total', String(quote.total));

    try {
      const [res] = await Promise.all([
        fetch(form.action, { method: 'POST', body: fd, headers: { Accept: 'application/json' } }),
        wait(reduce() ? 300 : 1900),
      ]);
      const body = await res.json().catch(() => ({}));
      if (!res.ok || !body.ok) {
        const err = new Error(body.error || (res.status === 400 ? 'Беттің мерзімі өтті. Бетті жаңартыңыз.' : 'Төлем өтпеді.'));
        err.errors = body.errors;
        throw err;
      }
      success(body.receipt, body.billing, clone);
    } catch (err) {
      dlg.classList.remove('is-processing');
      result.hidden = true;
      resetTitles();
      showError(err.message);
      Object.entries(err.errors || {}).forEach(([k, m]) => setErr(k, m));
      if (/Баға жаңарды/.test(err.message)) loadQuote();
      delete dlg.dataset.lock;
    } finally {
      busy = false;
      updatePay();
    }
  });

  function success(r, billing, clone) {
    clone.classList.add('is-paid');
    dlg.classList.remove('is-processing');
    dlg.classList.add('is-done');
    setStep('done');
    titleEl.textContent = 'Бәрі дайын!';
    subEl.textContent = `Жазылым ${r.valid_until} дейін белсенді`;
    $('[data-co-status]', dlg).textContent = 'Төлем сәтті өтті!';
    $('[data-co-status-sub]', dlg).textContent = 'Демо режим: ақша алынған жоқ';
    const rec = $('[data-co-receipt]', dlg);
    rec.replaceChildren(...[
      ['Түбіртек', r.receipt_no], ['Сома', money(r.total)], ['Карта', r.card], ['Мерзімі', r.valid_until],
    ].map(([k, v]) => {
      const div = document.createElement('div');
      const dt = document.createElement('dt'); dt.textContent = k;
      const dd = document.createElement('dd'); dd.textContent = v;
      div.append(dt, dd);
      return div;
    }));
    rec.hidden = false;
    $('[data-co-actions]', dlg).hidden = false;
    delete dlg.dataset.lock;
    // Карта деректерін бірден тазалаймыз.
    num.value = ''; exp.value = ''; cvv.value = '';
    renderCard();
    updateSettings(billing);
    $('[data-co-actions] [data-close]', dlg).focus();
  }

  /* Баптаулардағы «Тариф және төлем» картасы */
  function updateSettings(b) {
    if (!b) return;
    $$('[data-bill-status]').forEach((el) => { el.textContent = b.status.label; });
    $$('.trial3').forEach((el) => { el.hidden = true; });
    const list = $('[data-bill-history]');
    if (!list) return;
    const check = '<svg class="ico" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';
    list.replaceChildren(...b.history.slice(0, 4).map((h) => {
      const li = document.createElement('li');
      const icon = document.createElement('span'); icon.innerHTML = check;
      const div = document.createElement('div');
      const strong = document.createElement('strong'); strong.textContent = `${h.period_label} · ${money(h.total)}`;
      const small = document.createElement('small'); small.textContent = `${h.receipt_no} · ${h.card}`;
      div.append(strong, small);
      const time = document.createElement('time'); time.textContent = h.created_at.slice(0, 10);
      li.append(icon, div, time);
      return li;
    }));
  }

  function resetTitles() {
    titleEl.textContent = initialTitle;
    subEl.textContent = initialSub;
  }
  function resetToForm() {
    dlg.classList.remove('is-processing', 'is-done');
    result.hidden = true;
    setStep('pay');
    resetTitles();
    showError('');
    ['holder', 'card_number', 'exp', 'cvv', 'promo'].forEach(clearErr);
    updatePay();
  }
  $('[data-co-again]', dlg).addEventListener('click', () => { resetToForm(); num.focus(); });
  dlg.addEventListener('close', () => {
    if (dlg.classList.contains('is-done')) resetToForm();
    num.value = ''; exp.value = ''; cvv.value = '';   // карта деректері жадта қалмайды
    card.classList.remove('is-flipped');
    manualFlip = false;
    renderCard();
  });

  /* Тегін кезең біткен: терезе бірден ашылады, Esc/фон арқылы жабылмайды, төлегеннен кейін — қосымшаға. */
  if (locked) {
    dlg.addEventListener('cancel', (e) => e.preventDefault());
    // Chrome қолданушы әрекетінсіз Esc-ті бәрібір орындайды — терезені бірден қайта ашамыз.
    dlg.addEventListener('close', () => { setTimeout(() => { if (!dlg.open) dlg.showModal(); }, 0); });
    $('[data-co-finish]', dlg).addEventListener('click', () => { location.href = '/dashboard'; });
    $('[data-co-again]', dlg).hidden = true;
    dlg.showModal();
    loadQuote();
    setTimeout(() => holder.focus(), 80);
  }

  window.dcCheckout = {
    onOpen() {
      if (!quote) loadQuote();
      setTimeout(() => holder.focus(), 80);
    },
  };
  renderCard();
})();

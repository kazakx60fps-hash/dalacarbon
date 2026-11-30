/* DalaCarbon AI — ИИ көмекші (сайт). Сервер: POST /dashboard/assistant → Gemini агенті.
   Әңгіме тек осы браузер қойындысында сақталады (sessionStorage). */
(() => {
  'use strict';

  const $ = (sel, root = document) => root.querySelector(sel);
  const fab = $('#ai-fab');
  const panel = $('#ai-panel');
  if (!fab || !panel) return;

  const log = $('#ai-log');
  const form = $('#ai-form');
  const input = $('textarea', form);
  const send = $('.ai-send', form);
  const chips = $('#ai-chips');
  const KEY = 'dalacarbon.ai';
  const TOOL_LABELS = {
    get_overview: 'Шолу', list_parcels: 'Алқаптар', estimate_carbon: 'Есептеу', get_monthly_sequestration: 'Талдау',
    get_schedule: 'Кесте', get_messages: 'Хабарлар', get_ndvi_map_info: 'NDVI картасы',
  };

  let history = [];
  try { history = JSON.parse(sessionStorage.getItem(KEY) || '[]').filter((m) => m && m.text); } catch { history = []; }
  const save = () => { try { sessionStorage.setItem(KEY, JSON.stringify(history.slice(-30))); } catch { /* жеке режим */ } };
  let busy = false;

  /* ── Қарапайым Markdown → DOM (тек **қалың**, «- » тізім, «1. » нөмірлі тізім). innerHTML жоқ. ── */
  function inline(parent, text) {
    text.split(/(\*\*[^*]+\*\*)/g).forEach((part) => {
      if (!part) return;
      if (/^\*\*[^*]+\*\*$/.test(part)) {
        const b = document.createElement('strong');
        b.textContent = part.slice(2, -2);
        parent.append(b);
      } else parent.append(document.createTextNode(part.replace(/\*\*/g, '')));
    });
  }
  function renderMarkdown(el, text) {
    let list = null;
    text.replace(/\r/g, '').split('\n').forEach((raw) => {
      const line = raw.trim();
      const bullet = line.match(/^[-*•]\s+(.*)$/);
      const num = line.match(/^\d+[.)]\s+(.*)$/);
      if (bullet || num) {
        const tag = bullet ? 'UL' : 'OL';
        if (!list || list.tagName !== tag) { list = document.createElement(tag); el.append(list); }
        const li = document.createElement('li');
        inline(li, (bullet || num)[1]);
        list.append(li);
        return;
      }
      list = null;
      if (!line) return;
      const p = document.createElement('p');
      inline(p, line.replace(/^#+\s*/, ''));
      el.append(p);
    });
  }

  function bubble(role, text, tools) {
    const div = document.createElement('div');
    div.className = 'ai-msg ai-msg--' + (role === 'user' ? 'user' : 'bot');
    if (role === 'user') div.textContent = text;
    else renderMarkdown(div, text);
    const names = [...new Set(tools || [])].map((t) => TOOL_LABELS[t]).filter(Boolean);
    if (names.length) {
      const row = document.createElement('div');
      row.className = 'ai-tools';
      row.setAttribute('aria-label', 'Қолданылған деректер');
      names.forEach((n) => { const s = document.createElement('span'); s.textContent = n; row.append(s); });
      div.append(row);
    }
    log.append(div);
    scrollDown();
    return div;
  }
  const scrollDown = () => requestAnimationFrame(() => { log.scrollTop = log.scrollHeight; });

  function renderAll() {
    log.querySelectorAll('.ai-msg:not(.ai-msg--hello)').forEach((n) => n.remove());
    history.forEach((m) => bubble(m.role, m.text, m.tools));
    chips.hidden = history.length > 0;
  }

  function autosize() {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, 130) + 'px';
    input.style.overflowY = input.scrollHeight > 130 ? 'auto' : 'hidden';
    send.disabled = busy || !input.value.trim();
  }

  async function ask(text) {
    text = text.trim();
    if (!text || busy) return;
    busy = true;
    chips.hidden = true;
    history.push({ role: 'user', text });
    save();
    bubble('user', text);
    input.value = '';
    autosize();

    const typing = document.createElement('div');
    typing.className = 'ai-msg ai-msg--bot ai-typing';
    typing.setAttribute('aria-label', 'Көмекші жазып жатыр');
    typing.innerHTML = '<i></i><i></i><i></i>';
    log.append(typing);
    log.setAttribute('aria-busy', 'true');
    scrollDown();

    const fd = new FormData();
    fd.append('csrf_token', $('input[name="csrf_token"]', form).value);
    fd.append('messages', JSON.stringify(history.map(({ role, text: t }) => ({ role, text: t }))));
    try {
      const res = await fetch(form.action, { method: 'POST', body: fd, headers: { Accept: 'application/json' } });
      const body = await res.json().catch(() => ({}));
      typing.remove();
      if (!res.ok || !body.ok) throw new Error(body.error || (res.status === 400 ? 'Беттің мерзімі өтті. Бетті жаңартыңыз.' : 'Жауап алу мүмкін болмады.'));
      history.push({ role: 'assistant', text: body.reply, tools: body.tools });
      save();
      bubble('assistant', body.reply, body.tools);
    } catch (err) {
      typing.remove();
      history.pop(); // жауапсыз сұрақты тарихта қалдырмаймыз — «Қайталау» оны қайта жібереді
      save();
      const div = document.createElement('div');
      div.className = 'ai-msg ai-msg--err';
      div.setAttribute('role', 'alert');
      div.append(document.createTextNode(err.message || 'Қате шықты.'));
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.textContent = 'Қайталау';
      retry.addEventListener('click', () => {
        div.remove();
        log.querySelectorAll('.ai-msg--user').forEach((n, i, all) => { if (i === all.length - 1) n.remove(); });
        ask(text);
      });
      div.append(retry);
      log.append(div);
      scrollDown();
    } finally {
      busy = false;
      log.setAttribute('aria-busy', 'false');
      autosize();
    }
  }

  /* ── Ашу / жабу ── */
  function open() {
    if (!panel.hidden) { input.focus(); return; }
    panel.hidden = false;
    panel.classList.remove('is-closing');
    panel.classList.add('is-open');
    fab.setAttribute('aria-expanded', 'true');
    scrollDown();
    setTimeout(() => input.focus(), 60);
  }
  function close() {
    if (panel.hidden) return;
    panel.classList.remove('is-open');
    panel.classList.add('is-closing');
    fab.setAttribute('aria-expanded', 'false');
    const done = () => { panel.hidden = true; panel.classList.remove('is-closing'); fab.focus(); };
    if (getComputedStyle(panel).animationName === 'none') done();
    else panel.addEventListener('animationend', done, { once: true });
  }

  fab.addEventListener('click', open);
  $('#ai-close').addEventListener('click', close);
  $('#ai-reset').addEventListener('click', () => {
    if (busy) return;
    history = [];
    save();
    renderAll();
    input.focus();
  });
  panel.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(); } });
  chips.addEventListener('click', (e) => { const c = e.target.closest('[data-q]'); if (c) ask(c.dataset.q); });
  form.addEventListener('submit', (e) => { e.preventDefault(); ask(input.value); });
  input.addEventListener('input', autosize);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(input.value); }
  });

  window.dcAssistant = { open, close, ask };
  renderAll();
  autosize();
})();

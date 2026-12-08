/* GSC-1906 portfolio — vanilla JS, no dependencies. */
(() => {
  'use strict';

  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const root = document.documentElement;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const EMAIL = 'gsasidhar06@gmail.com';

  // API base: empty = same origin (page served by the FastAPI backend).
  const apiBase = ($('meta[name="api-base"]')?.content || '').replace(/\/+$/, '');
  const canCallApi = apiBase !== '' || location.protocol.startsWith('http');

  /* ------------------------------ theme ------------------------------ */
  const themeBtn = $('#theme-toggle');
  const themeLabel = $('#theme-label');
  const syncTheme = () => {
    const dark = root.dataset.theme === 'dark';
    themeLabel.textContent = dark ? 'Dark' : 'Light';
    themeBtn.setAttribute('aria-pressed', String(dark));
    $('meta[name="theme-color"]').content = dark ? '#0C100D' : '#F1EDE2';
  };
  themeBtn.addEventListener('click', () => {
    root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
    try { localStorage.setItem('theme', root.dataset.theme); } catch (e) { /* private mode */ }
    syncTheme();
  });
  syncTheme();

  /* ------------------------- reveal on scroll ------------------------- */
  const reveals = $$('[data-reveal]');
  if ('IntersectionObserver' in window && !reduced) {
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); }
      }
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.08 });
    reveals.forEach((el) => io.observe(el));
  } else {
    reveals.forEach((el) => el.classList.add('in'));
  }

  /* --------------------------- active nav link --------------------------- */
  const navLinks = new Map($$('.nav li a').map((a) => [a.getAttribute('href').slice(1), a]));
  if ('IntersectionObserver' in window) {
    const spy = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue;
        navLinks.forEach((a) => a.classList.remove('on'));
        navLinks.get(e.target.id)?.classList.add('on');
      }
    }, { rootMargin: '-45% 0px -50% 0px' });
    navLinks.forEach((_, id) => { const s = document.getElementById(id); if (s) spy.observe(s); });
  }

  /* ----------------------------- oscilloscope -----------------------------
     CH1 is an analog signal; CH2 is that same signal after a comparator —
     i.e. turned into bits. Pointer X sets the input frequency.            */
  const canvas = $('#scope');
  if (canvas) {
    const ctx = canvas.getContext('2d');
    const freqOut = $('#scope-freq');
    const css = getComputedStyle(root);
    const C1 = css.getPropertyValue('--trace-1').trim() || '#4BE3A0';
    const C2 = css.getPropertyValue('--trace-2').trim() || '#FF6A2B';
    let w = 0, h = 0, freq = 2, target = 2, visible = true, raf = 0;

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const r = canvas.getBoundingClientRect();
      w = r.width; h = r.height;
      canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    const signal = (p, t) =>
      0.68 * Math.sin(2 * Math.PI * freq * p + t) + 0.26 * Math.sin(2 * Math.PI * freq * 2.7 * p - t * 1.3);

    const draw = (ms) => {
      const t = ms / 900;
      freq += (target - freq) * 0.06;
      ctx.clearRect(0, 0, w, h);

      // graticule
      ctx.lineWidth = 1;
      ctx.strokeStyle = 'rgba(255,255,255,0.07)';
      ctx.beginPath();
      for (let i = 1; i < 10; i++) { const x = Math.round((w / 10) * i) + 0.5; ctx.moveTo(x, 0); ctx.lineTo(x, h); }
      for (let i = 1; i < 6; i++) { const y = Math.round((h / 6) * i) + 0.5; ctx.moveTo(0, y); ctx.lineTo(w, y); }
      ctx.stroke();

      const mid1 = h * 0.3, amp1 = h * 0.2;
      const lo2 = h * 0.88, hi2 = h * 0.64;

      // comparator threshold
      ctx.setLineDash([4, 6]);
      ctx.strokeStyle = 'rgba(255,255,255,0.28)';
      ctx.beginPath(); ctx.moveTo(0, mid1); ctx.lineTo(w, mid1); ctx.stroke();
      ctx.setLineDash([]);

      // CH1 analog
      ctx.lineWidth = 2; ctx.lineJoin = 'round';
      ctx.strokeStyle = C1; ctx.shadowColor = C1; ctx.shadowBlur = 10;
      ctx.beginPath();
      for (let x = 0; x <= w; x += 2) {
        const y = mid1 - signal(x / w, t) * amp1;
        x ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
      }
      ctx.stroke();

      // CH2 digital
      ctx.strokeStyle = C2; ctx.shadowColor = C2;
      ctx.beginPath();
      let prev = null;
      for (let x = 0; x <= w; x += 1) {
        const bit = signal(x / w, t) > 0;
        const y = bit ? hi2 : lo2;
        if (prev === null) ctx.moveTo(x, y);
        else if (bit !== prev) { ctx.lineTo(x, prev ? hi2 : lo2); ctx.lineTo(x, y); }
        prev = bit;
      }
      ctx.lineTo(w, prev ? hi2 : lo2);
      ctx.stroke();
      ctx.shadowBlur = 0;

      freqOut.textContent = `f = ${freq.toFixed(1)} Hz`;
      if (visible && !reduced) raf = requestAnimationFrame(draw);
    };

    const start = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(draw); };

    canvas.addEventListener('pointermove', (e) => {
      const r = canvas.getBoundingClientRect();
      target = 1 + ((e.clientX - r.left) / r.width) * 5;
      if (reduced) { freq = target; start(); }
    });
    canvas.addEventListener('pointerleave', () => { target = 2; });

    new ResizeObserver(() => { resize(); if (reduced || !visible) draw(0); }).observe(canvas);
    if ('IntersectionObserver' in window) {
      new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) start(); }).observe(canvas);
    }
    resize(); start();
  }

  /* ------------------------------ live stats ------------------------------
     Optional: if the backend is reachable, replace the static numbers with
     current ones. If not, the page simply keeps what is written in the HTML. */
  const setLive = (key, value) => {
    if (value === null || value === undefined || value === '') return false;
    $$(`[data-live="${key}"]`).forEach((el) => { el.textContent = value; });
    return true;
  };
  const loadStats = async () => {
    if (!canCallApi) return;
    try {
      const res = await fetch(`${apiBase}/api/stats`, { signal: AbortSignal.timeout(6000) });
      if (!res.ok) return;
      const s = await res.json();
      let any = false;
      // the page reports the Codeforces *max* rating, so prefer that
      if (s.codeforces) any = setLive('cf-rating', s.codeforces.max_rating ?? s.codeforces.rating) || any;
      if (s.leetcode) any = setLive('lc-rating', s.leetcode.rating) || any;
      if (any) $('#live-tag').hidden = false;
    } catch (e) { /* offline or static hosting — keep the static values */ }
  };
  loadStats();

  /* ----------------------------- contact form ----------------------------- */
  const form = $('#contact-form');
  if (form) {
    const status = $('#contact-status');
    const submit = $('#contact-submit');
    const say = (msg, kind = '') => { status.textContent = msg; status.className = `form-status ${kind}`; };

    const rules = {
      name: (v) => (v.length >= 2 ? '' : 'please add your name'),
      email: (v) => (/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v) ? '' : 'that email looks off'),
      message: (v) => (v.length >= 10 ? '' : 'a few more words, please'),
    };
    const check = (input) => {
      const err = rules[input.name]?.(input.value.trim()) || '';
      const field = input.closest('.field');
      field.classList.toggle('bad', !!err);
      field.querySelector('label').dataset.error = err;
      input.setAttribute('aria-invalid', String(!!err));
      return !err;
    };
    $$('.field input, .field textarea', form).forEach((input) => {
      input.addEventListener('blur', () => { if (input.value) check(input); });
      input.addEventListener('input', () => { if (input.closest('.field').classList.contains('bad')) check(input); });
    });

    const mailto = (d) =>
      `mailto:${EMAIL}?subject=${encodeURIComponent(`Portfolio enquiry from ${d.name}`)}` +
      `&body=${encodeURIComponent(`${d.message}\n\n— ${d.name} (${d.email})`)}`;

    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const inputs = $$('.field input, .field textarea', form);
      const bad = inputs.filter((i) => !check(i));
      if (bad.length) { bad[0].focus(); say('Please fix the highlighted fields.', 'err'); return; }

      const data = Object.fromEntries(new FormData(form));
      for (const k of Object.keys(data)) data[k] = String(data[k]).trim();

      const fallback = () => {
        say('No server here — opening your mail app with the message filled in.');
        location.href = mailto(data);
      };
      if (!canCallApi) { fallback(); return; }

      submit.disabled = true;
      say('Sending…');
      try {
        const res = await fetch(`${apiBase}/api/contact`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(data),
          signal: AbortSignal.timeout(10000),
        });
        if (res.ok) {
          form.reset();
          say('Message received — thank you. I will reply soon.', 'ok');
        } else if (res.status === 429) {
          say('Too many messages from this connection. Please try again later, or email me directly.', 'err');
        } else if (res.status === 422) {
          say('The server rejected that input. Please check the fields and try again.', 'err');
        } else {
          fallback(); // 404/405 on static hosting, or a server error
        }
      } catch (err) {
        fallback();
      } finally {
        submit.disabled = false;
      }
    });
  }
})();

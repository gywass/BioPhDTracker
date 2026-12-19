'use strict';
const $ = (id) => document.getElementById(id);
const token = location.hash.slice(1);
let S = null, openId = null, catalog = null, polling = false;

async function api(name, body = {}) {
  let r;
  try { r = await fetch('/api/' + name, { method: 'POST', headers: { 'X-Token': token }, body: JSON.stringify(body) }); }
  catch { throw new Error('The app has stopped. Open BioPhDTracker again to continue.'); }
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || 'Something went wrong.');
  return j;
}
// Holds a connection open so that, in browser mode, the app can tell when its last tab is closed.
async function stayConnected() {
  for (let tries = 0; tries < 5; tries++) {
    try {
      const r = (await fetch('/api/alive', { method: 'POST', headers: { 'X-Token': token } })).body.getReader();
      while (!(await r.read()).done) tries = 0;
    } catch { /* try again */ }
    await new Promise((ok) => setTimeout(ok, 1000));
  }
  say('The app has stopped. Open BioPhDTracker again to continue.');
}
function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k === 'class' ? n.className = v : k in n ? n[k] = v : n.setAttribute(k, v);
  n.append(...kids.filter((k) => k != null));
  return n;
}
const link = (text, url) => el('button', { type: 'button', class: 'link', textContent: text, onclick: () => api('open', { url }).catch(say) });
const utc = (iso) => { const [y, m, d] = iso.split('-').map(Number); return Date.UTC(y, m - 1, d); };
const fmt = (iso, year = true) => new Date(utc(iso)).toLocaleDateString('en-US', { month: 'short', day: 'numeric', ...(year && { year: 'numeric' }), timeZone: 'UTC' });
const TABS = ['checklist', 'invites', 'offers', 'about']; // left to right
// Each timeline section: its words, and the days from Dec 1 its chart covers.
const VIEWS = {
  invites: { title: 'When interview invites arrive', chart: 'PhD interview invites', one: 'interview invite', past: 'Past invite', now: 'Invite this cycle', head: 'Expected invites', extra: 'Deadline', out: 'with invites reported',
    start: -16, end: 120, ticks: [[0, 'Dec 1'], [31, 'Jan 1'], [62, 'Feb 1'], [90, 'Mar 1']] },
  offers: { title: 'When acceptances arrive', chart: 'PhD acceptances', one: 'acceptance', past: 'Past acceptance', now: 'Acceptance this cycle', head: 'Expected acceptances', extra: 'Official timing, per GradGossip', out: 'with acceptances reported',
    start: 0, end: 150, ticks: [[0, 'Dec 1'], [31, 'Jan 1'], [62, 'Feb 1'], [90, 'Mar 1'], [121, 'Apr 1'], [150, 'Apr 30']] },
};
let view = 'about'; // the landing page
const NAMES = { checklist: 'Your Programs', invites: 'Interviews', offers: 'Acceptances' };
const shown = (v = view) => S.programs.filter((p) => !(p.off || []).includes(v));
const part = (p) => p.analysis[view];
const seasonDay = (iso) => { const [y, m] = iso.split('-').map(Number); return (utc(iso) - Date.UTC(m >= 7 ? y : y - 1, 11, 1)) / 864e5; };

let noticeTimer;
function say(msg, undo = false) {
  $('notice').firstElementChild.textContent = msg.message || msg;
  $('undo').hidden = !undo; $('notice').hidden = false;
  clearTimeout(noticeTimer); noticeTimer = setTimeout(() => { $('notice').hidden = true; }, 12000);
}

async function load() {
  S = await api('state');
  render();
  if (S.busy && !polling) {
    polling = true;
    const tick = async () => {
      try { S = await api('state'); } catch (e) { polling = false; return say(e); }
      render();
      if (S.busy) setTimeout(tick, 800); else { polling = false; say('Update finished.' + failures()); }
    };
    setTimeout(tick, 800);
  }
}
const failures = () => { const n = S.programs.filter((p) => Object.keys(p.errors).length).length; return n ? ` ${n} program${n > 1 ? 's' : ''} had a source that could not be read; earlier data was kept.` : ''; };

function render() {
  const isList = view === 'checklist', about = view === 'about', V = VIEWS[view], list = V ? shown() : S.programs, n = list.length;
  for (const k of TABS) { const on = k === view, b = $('tab-' + k); b.setAttribute('aria-selected', on); b.tabIndex = on ? 0 : -1; }
  document.querySelectorAll('.chartOnly').forEach((b) => { b.hidden = isList || about; }); $('add').hidden = about; $('clear').hidden = about || !(isList ? S.checklist.length : n); $('about').hidden = !about; document.querySelectorAll('.checkOnly').forEach((b) => { b.hidden = !isList || !n; });
  if (V) $('full').setAttribute('aria-labelledby', 'tab-' + view);
  $('dRefresh').disabled = $('refresh').disabled = !!S.busy || !n; $('save').disabled = !n;
  if (S.warning) { say(S.warning); S.warning = ''; }
  $('full').hidden = !V || !n; $('checklist').hidden = !isList || !S.checklist.length;
  $('empty').hidden = about || (isList ? S.checklist.length > 0 : n > 0); $('examples').hidden = n > 0;
  if (about) { $('summary').textContent = ''; return; }
  $('emptyTitle').textContent = isList ? 'You haven’t added any programs yet' : 'No programs yet';
  $('emptyText').textContent = isList ? 'Add any bioscience PhD program to check off interview offers, acceptances and anything else you want to follow. It also goes on the Interviews and Acceptances charts.' : 'Add any bioscience PhD program by name. The app looks it up on GradCafe, GradGossip and two applicant spreadsheets.';
  if (isList) {
    const got = (label) => S.checklist.filter((c) => c.items.some((i) => i.done && i.label === label)).length;
    $('summary').textContent = S.checklist.length ? `${S.checklist.length} program${S.checklist.length > 1 ? 's' : ''}: ${got('Interview offer received')} interview offer${got('Interview offer received') === 1 ? '' : 's'}, ${got('Acceptance received')} acceptance${got('Acceptance received') === 1 ? '' : 's'}` : 'Your own results';
    if (S.busy) $('summary').textContent += `. Looking up ${S.busy.name} for the charts…`;
    return drawChecklist();
  }
  const out = list.filter((p) => part(p).out).length;
  $('chartTitle').textContent = V.title; $('expHead').textContent = V.head; $('extraHead').textContent = V.extra;
  $('method').textContent = `Expected dates span the ${view === 'offers' ? 'acceptance' : 'invite'} dates applicants reported on GradCafe in up to five recent cycles. Confidence is high when three or more cycles fall within three weeks.${view === 'offers' ? ' This shows when a program tends to send acceptances, not your chance of getting one. Official timing is GradGossip’s summary of program pages, so check the program’s own site.' : ''} Reports are posted by applicants and can be wrong.`;
  $('summary').textContent = S.busy ? `Checking ${S.busy.done + 1} of ${S.busy.total}: ${S.busy.name}…`
    : n ? `Fall ${S.cycle} entry: ${out} of ${n} program${n > 1 ? 's' : ''} ${V.out}` : `Fall ${S.cycle} entry`;
  if (n) { drawChart(); drawRows(); }
}

function drawRows() {
  $('rows').replaceChildren(...shown().map((p) => {
    const A = p.analysis, a = part(p), offers = view === 'offers', checks = Object.values(p.checked).sort(), bad = Object.entries(p.errors);
    const open = () => showDetail(p.id);
    return el('tr', {},
      el('td', { class: 'name' }, el('button', { type: 'button', class: 'link', textContent: p.program, onclick: open }), el('small', { textContent: p.university })),
      el('td', {}, el('span', { class: a.out ? 'out' : '', textContent: a.status }), a.verified ? el('small', { textContent: 'Marked verified in a spreadsheet' }) : null,
        ...(offers ? [] : A.interview_info.slice(0, 1).map((t) => el('small', { textContent: 'Interview: ' + t }))),
        el('small', { class: bad.length ? 'warn' : '', textContent: bad.length ? 'Could not read ' + bad.map(([k]) => k).join(', ') : checks.length ? 'Checked ' + new Date(checks.at(-1)).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : 'Not checked yet' })),
      el('td', { textContent: a.expected }),
      el('td', {}, a.confidence === 'None' ? '–' : a.confidence, a.cycles_used.length ? el('small', { textContent: `${a.cycles_used.length} past cycle${a.cycles_used.length > 1 ? 's' : ''}` }) : null),
      el('td', { textContent: offers ? (p.gradgossip || {}).decisions || '–' : A.deadline ? fmt(A.deadline) : '–' }),
      el('td', {}, A.rejections || '–', A.rejection_count ? el('small', { textContent: `${A.rejection_count} report${A.rejection_count > 1 ? 's' : ''}` }) : null),
      el('td', { class: 'act' }, el('button', { type: 'button', textContent: 'Refresh', disabled: !!S.busy, ariaLabel: `Refresh ${p.university} ${p.program}`, onclick: () => run(() => api('refresh', { id: p.id })) }), ' ',
        el('button', { type: 'button', class: 'danger', textContent: 'Remove', ariaLabel: `Remove ${p.university} ${p.program} from ${NAMES[view]}`, onclick: () => remove(p) })));
  }));
}

// ---------- chart ----------
const NS = 'http://www.w3.org/2000/svg';
function drawChart() {
  const box = $('chart'), V = VIEWS[view], programs = V ? shown() : []; if (!programs.length) return;
  box.replaceChildren(); const START = V.start, END = V.end;
  const css = getComputedStyle(document.documentElement), c = (k) => css.getPropertyValue('--' + k).trim();
  const W = Math.max(box.clientWidth, 320), narrow = W < 640, rowH = narrow ? 52 : 48, left = narrow ? 8 : 318, right = 14;
  const font = 'system-ui, -apple-system, "Segoe UI", sans-serif';
  const svg = document.createElementNS(NS, 'svg');
  const add = (tag, at, text) => { const n = document.createElementNS(NS, tag); for (const k in at) n.setAttribute(k, at[k]); if (text != null) n.textContent = text; svg.append(n); return n; };
  const label = (x, y, t, at = {}) => add('text', { x, y, 'font-family': font, 'font-size': 12, fill: c('muted'), ...at }, t);
  const tip = el('div', { class: 'tip', hidden: true });
  const hover = (n, title, lines, p) => {
    n.setAttribute('data-mark', ''); n.setAttribute('tabindex', '0'); n.setAttribute('role', 'button'); n.setAttribute('aria-label', [title, ...lines].join('. '));
    const show = () => {
      tip.replaceChildren(el('b', { textContent: title }), ...lines.filter(Boolean).map((t) => el('span', { textContent: t })));
      tip.hidden = false; const b = box.getBoundingClientRect(), r = n.getBoundingClientRect();
      tip.style.left = Math.max(0, Math.min(r.left - b.left + 12, b.width - tip.offsetWidth)) + 'px'; tip.style.top = r.bottom - b.top + 6 + 'px';
    };
    n.onpointerenter = n.onfocus = show; n.onpointerleave = n.onblur = () => { tip.hidden = true; };
    n.onclick = () => showDetail(p.id); n.onkeydown = (e) => { if (e.key === 'Enter') showDetail(p.id); };
  };
  const diamond = (x, y, s, at) => add('path', { d: `M${x} ${y - s}L${x + s} ${y}L${x} ${y + s}L${x - s} ${y}Z`, ...at });
  const ring = { stroke: c('surface'), 'stroke-width': 2 };
  const showRej = $('rejections').checked;

  // title and legend sit inside the image so a saved copy explains itself
  add('rect', { x: 0, y: 0, width: W, height: '100%', fill: c('surface') });
  label(8, 18, `${V.chart}, Fall ${S.cycle} entry (as of ${fmt(S.today)})`, { fill: c('ink'), 'font-size': 13, 'font-weight': 600 });
  let lx = 8, ly = 40;
  const items = [['Expected window', (x) => add('rect', { x, y: ly - 10, width: 14, height: 11, rx: 2, fill: c('window'), 'fill-opacity': .3, stroke: c('window') })],
    [V.past, (x) => add('circle', { cx: x + 7, cy: ly - 4, r: 5, fill: c('past') })],
    [V.now, (x) => diamond(x + 7, ly - 4, 7, { fill: c('now') })],
    ['Today', (x) => add('line', { x1: x + 7, x2: x + 7, y1: ly - 11, y2: ly + 2, stroke: c('ink'), 'stroke-width': 2 })],
    ...(showRej ? [['Past rejection', (x) => label(x + 2, ly, '×', { 'font-size': 15, 'font-weight': 700 })]] : [])];
  items.forEach(([t, f]) => { const w = 34 + t.length * 6.6; if (lx + w > W) { lx = 8; ly += 20; } f(lx); label(lx + 20, ly, t); lx += w; });
  const top = ly + 16, H = top + rowH * programs.length + 28;
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('width', W); svg.setAttribute('height', H);
  svg.setAttribute('role', 'group'); svg.setAttribute('aria-label', `Timeline of ${V.one}s by program`);
  const X = (d) => left + (Math.min(END, Math.max(START, d)) - START) / (END - START) * (W - left - right);
  V.ticks.forEach(([d, t]) => {
    add('line', { x1: X(d), x2: X(d), y1: top, y2: H - 24, stroke: c('grid') }); label(X(d), H - 8, t, { 'text-anchor': d === END ? 'end' : narrow && d === START ? 'start' : 'middle' });
  });
  const td = seasonDay(S.today);
  if (td >= START && td <= END) add('line', { x1: X(td), x2: X(td), y1: top, y2: H - 24, stroke: c('ink'), 'stroke-width': 2, 'pointer-events': 'none' });
  programs.forEach((p, i) => {
    const a = part(p), y = top + i * rowH + (narrow ? 34 : rowH / 2), name = `${p.university}: ${p.program}`, max = narrow ? Math.floor((W - 44) / 7) : 42;
    const cut = (s) => s.length > max ? s.slice(0, max - 1) + '…' : s;
    add('line', { x1: left, x2: W - right, y1: y, y2: y, stroke: c('grid') });
    // say so when no source has anything for this chart
    const none = !a.out && !a.window && !a.past.length ? Object.keys(p.checked).length ? 'No information available' : 'Not checked yet' : '';
    const up = none ? narrow ? 5 : 7 : 0;
    const t = label(narrow ? 8 : left - 12, narrow ? y - 16 - up : y - 2 - up, cut(narrow ? name : p.program), { fill: c('ink'), 'text-anchor': narrow ? 'start' : 'end' });
    if (!narrow) label(left - 12, y + 12 - up, cut(p.university), { 'text-anchor': 'end', 'font-size': 11 });
    if (none) label(narrow ? 8 : left - 12, narrow ? y - 6 : y + 18, none, { 'text-anchor': narrow ? 'start' : 'end', 'font-size': 11, 'font-style': 'italic' });
    t.append(Object.assign(document.createElementNS(NS, 'title'), { textContent: name }));
    // remove button; left out of saved images
    const bx = narrow ? W - right - 22 : 2, by = narrow ? y - 31 : y - 11;
    const x = add('g', { class: 'remove', 'data-ui': '', role: 'button', tabindex: 0, 'aria-label': `Remove ${name} from ${NAMES[view]}` });
    x.append(...[add('rect', { x: bx, y: by, width: 22, height: 22, rx: 5, fill: c('surface'), stroke: c('axis') }),
      add('path', { d: `M${bx + 7} ${by + 7}l8 8m0 -8l-8 8`, stroke: c('bad'), 'stroke-width': 2, 'stroke-linecap': 'round' }),
      add('title', {}, `Remove from ${NAMES[view]}`)]);
    x.onclick = () => remove(p); x.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); remove(p); } };
    if (a.window) {
      const x1 = X(seasonDay(a.window[0])), x2 = X(seasonDay(a.window[1]));
      hover(add('rect', { x: x1, y: y - 10, width: Math.max(6, x2 - x1), height: 20, rx: 4, fill: c('window'), 'fill-opacity': .3, stroke: c('window') }),
        name, [`Expected: ${fmt(a.window[0], false)} – ${fmt(a.window[1], false)}`, `Confidence: ${a.confidence}`, a.status], p);
    }
    if (showRej) p.analysis.others.filter((m) => m.kind === 'Rejected').forEach((m) => { const d = seasonDay(m.date); if (d >= START && d <= END) hover(label(X(d), y + 5, '×', { 'text-anchor': 'middle', 'font-size': 16, 'font-weight': 700 }), `${fmt(m.date)} · rejection`, [m.source, m.comment.slice(0, 140)], p); });
    a.past.filter((m) => a.cycles_used.includes(m.entry_year)).forEach((m) => hover(add('circle', { cx: X(seasonDay(m.date)), cy: y, r: 5.5, fill: c('past'), ...ring }), `${fmt(m.date)} · Fall ${m.entry_year} cycle`, [`Past ${V.one} reported`, m.source, m.comment.slice(0, 140)], p));
    a.current.forEach((m) => hover(diamond(X(seasonDay(m.date)), y, 8, { fill: c('now'), ...ring }), `${fmt(m.date)} · this cycle`, [`Reported ${V.one}`, m.source, m.comment.slice(0, 140)], p));
  });
  box.append(svg, tip);
}

async function saveImage() {
  const svg = $('chart').querySelector('svg').cloneNode(true), w = +svg.getAttribute('width'), h = +svg.getAttribute('height');
  svg.querySelectorAll('[data-ui]').forEach((n) => n.remove());
  const img = new Image();
  img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(new XMLSerializer().serializeToString(svg));
  await img.decode();
  const cv = el('canvas', { width: w * 2, height: h * 2 }), g = cv.getContext('2d');
  g.scale(2, 2); g.drawImage(img, 0, 0, w, h);
  say('Saved ' + (await api('image', { png: cv.toDataURL('image/png'), kind: view })).path);
}

// ---------- checklist ----------
let drawnList = '';
function drawChecklist() {
  // leave it alone while nothing changed, so a lookup in the background doesn't interrupt typing
  const now = JSON.stringify(S.checklist); if (now === drawnList) return; drawnList = now;
  const focus = document.activeElement?.dataset?.key;
  // keep half-typed items when the list is redrawn
  const drafts = Object.fromEntries([...document.querySelectorAll('.check form input')].map((i) => [i.dataset.key, i.value]));
  $('checklist').replaceChildren(...S.checklist.map((c) => {
    const done = c.items.filter((i) => i.done).length, name = `${c.university} ${c.program}`;
    const change = (i, body) => run(() => api('item_edit', { id: c.id, item: i.id, ...body }));
    const text = el('input', { placeholder: 'Add your own item', ariaLabel: `New item for ${name}`, value: drafts['new' + c.id] || '' }); text.dataset.key = 'new' + c.id;
    return el('section', { class: 'card check' },
      el('header', {}, el('div', {}, el('h2', { textContent: c.program }), el('div', { class: 'muted', textContent: c.university })),
        el('button', { type: 'button', class: 'danger', textContent: 'Remove', ariaLabel: `Remove ${name} from Your Programs`, onclick: async () => { if (await run(() => api('check_remove', { id: c.id }))) say(`Removed ${c.university} – ${c.program} from Your Programs.`, true); } })),
      el('p', { class: 'muted count', textContent: `${done} of ${c.items.length} checked off` }),
      el('progress', { max: c.items.length || 1, value: done, ariaLabel: `${name} progress` }),
      el('ul', {}, ...c.items.map((i) => {
        const box = el('input', { type: 'checkbox', checked: i.done, onchange: (e) => change(i, { done: e.target.checked }) }); box.dataset.key = i.id;
        return el('li', { class: i.done ? 'done' : '' }, el('label', {}, box, el('span', { textContent: i.label })),
          i.done ? el('input', { type: 'date', value: i.date, ariaLabel: `Date for ${i.label}`, onblur: (e) => { if (e.target.value !== i.date) change(i, { date: e.target.value }); } }) : null,
          el('button', { type: 'button', class: 'x', textContent: '×', ariaLabel: `Remove ${i.label}`, onclick: async () => { if (await run(() => api('item_edit', { id: c.id, item: i.id, remove: true }))) say(`Removed “${i.label}”.`, true); } }));
      })),
      el('form', { onsubmit: async (e) => { e.preventDefault(); const v = text.value; if (!v.trim()) return text.focus(); text.value = ''; if (!await run(() => api('item_add', { id: c.id, label: v }))) text.value = v; } }, text, el('button', { textContent: 'Add' })));
  }));
  if (focus) document.querySelector(`[data-key="${CSS.escape(focus)}"]`)?.focus();
}
function show(v, focus) { view = v; $('notice').hidden = true; render(); scrollTo(0, 0); if (focus) $('tab-' + v).focus(); }

// ---------- actions ----------
async function run(f) { try { await f(); await load(); return true; } catch (e) { say(e); return false; } }
async function remove(p) { if (await run(() => api('remove', { id: p.id, kind: view }))) { $('detail').close(); say(`Removed ${p.university} – ${p.program} from ${NAMES[view]}.`, true); } }
const fail = (dlg, e) => { $(dlg).querySelector('.error').textContent = e.message || e; };

function showResults() {
  const q = $('search').value.toLowerCase().split(/\s+/).filter(Boolean), list = $('results');
  if (!catalog) return list.replaceChildren(el('p', { class: 'muted', textContent: 'Loading the program list…' }));
  const hits = catalog.entries.filter((e) => { const t = (e.university + ' ' + e.program + ' ' + initials(e.university)).toLowerCase(); return q.every((w) => t.includes(w)); });
  list.replaceChildren(...hits.slice(0, 60).map((e) => el('li', {}, el('button', { type: 'button', textContent: `${e.university} – ${e.program}`, onclick: () => addProgram(e.university, e.program) }))),
    ...(hits.length ? hits.length > 60 ? [el('p', { class: 'muted', textContent: `${hits.length - 60} more. Type more letters to narrow the list.` })] : [] : [el('p', { class: 'muted', textContent: 'No match. You can type the name in below.' })]));
  if (catalog.errors.length) list.append(el('p', { class: 'warn', textContent: 'Could not read ' + catalog.errors.join('; ') }));
}
const initials = (u) => u.replace(/[^A-Za-z ]/g, ' ').split(/\s+/).filter((w) => w && !/^(of|the|and|at|in)$/i.test(w)).map((w) => w[0]).join('');
async function showAdd() {
  $('addDialog').querySelector('.error').textContent = ''; $('search').value = $('newUni').value = $('newProg').value = '';
  $('addTitle').textContent = view === 'checklist' ? 'Add to Your Programs' : 'Add a program';
  $('addDialog').showModal(); $('search').focus(); showResults();
  if (!catalog) try { catalog = await api('catalog'); if (catalog.errors.length && !catalog.entries.length) { fail('addDialog', 'The program list could not be loaded. You can still type a program in.'); } showResults(); } catch (e) { fail('addDialog', e); }
}
async function addProgram(university, program) {
  const list = view === 'checklist';
  try { await api(list ? 'check_add' : 'add', { university, program, kind: view }); $('addDialog').close(); await load(); say(`Added ${university} – ${program}${list ? ' here and to both charts' : ''}.` + (S.busy ? ' Looking it up now.' : '')); }
  catch (e) { fail('addDialog', e); }
}

function showDetail(id) {
  const p = S.programs.find((x) => x.id === id); if (!p) return;
  openId = id; const a = p.analysis, g = p.gradgossip || {};
  $('dTitle').textContent = `${p.university} – ${p.program}`;
  const facts = [['Interviews now', a.invites.status], ['Acceptances now', a.offers.status], ['Interviews', g.interviews], ['Decisions', g.decisions], ['Good to know', g.good_to_know], ...a.interview_info.map((t) => ['Reported', t])].filter(([, v]) => v);
  const dl = el('dl'); facts.forEach(([k, v]) => dl.append(el('dt', { textContent: k }), el('dd', { textContent: v })));
  const links = [g.official_url && link('Official program page', g.official_url), g.url && link('GradGossip page', g.url)].filter(Boolean);
  const all = [a.invites, a.offers].flatMap((k) => [...k.current, ...k.past, ...k.unused.map((m) => ({ ...m, skip: true }))]).concat(a.others).sort((x, y) => y.date.localeCompare(x.date));
  const list = el('ul', {}, ...all.map((m) => el('li', {}, `${fmt(m.date)}: ${m.kind === 'Interview' ? 'interview invite' : m.kind === 'Accepted' ? 'acceptance' : m.kind.toLowerCase()}${m.skip ? ' (not used in the estimate)' : ''}. `, m.link ? link(m.source, m.link) : m.source, m.comment ? ` “${m.comment}”` : '')));
  const errs = Object.entries(p.errors).map(([k, v]) => el('p', { class: 'warn', textContent: `${k}: ${v}. Earlier data was kept.` }));
  const none = Object.keys(p.checked).length && !all.length && !p.gradgossip && !Object.values(p.sheets).some(Boolean);
  $('dBody').replaceChildren(dl, ...errs, none ? el('p', { class: 'warn', textContent: 'No source lists this program under this name. Check the spelling or add another name below.' }) : '',
    el('p', {}, ...links.flatMap((l, i) => i ? [' · ', l] : [l])), el('h3', { textContent: `Reports (${all.length})` }), all.length ? list : el('p', { class: 'muted', textContent: 'None found.' }));
  $('eUni').value = p.university; $('eProg').value = p.program; $('eAlso').value = p.also.join('; ');
  $('eInvite').value = p.my_invite; $('eOffer').value = p.my_offer || ''; $('eDeadline').value = p.my_deadline; $('eNotes').value = p.notes;
  $('detail').querySelector('.error').textContent = '';
  if (!$('detail').open) $('detail').showModal();
  $('detail').scrollTop = 0;
}
$('dSave').onclick = async () => {
  try {
    await api('edit', { id: openId, changes: { university: $('eUni').value, program: $('eProg').value, also: $('eAlso').value.split(';'), my_invite: $('eInvite').value, my_offer: $('eOffer').value, my_deadline: $('eDeadline').value, notes: $('eNotes').value } });
    $('detail').close(); await load(); say('Changes saved.');
  } catch (e) { fail('detail', e); }
};
$('dRefresh').onclick = () => { $('detail').close(); run(() => api('refresh', { id: openId })); };
$('dRemove').onclick = () => remove(S.programs.find((p) => p.id === openId));

function sheetRow(s = { name: '', id: '', tabs: ['Biosciences'], entry_year: S.cycle }) {
  const f = (k, text, value) => el('label', {}, text, el('input', { value, name: k }));
  const row = el('div', { class: 'sheet' }, f('name', 'Name', s.name), f('link', 'Link', s.id ? `https://docs.google.com/spreadsheets/d/${s.id}/edit` : ''),
    el('div', { class: 'pair' }, f('tabs', 'Tabs to read, separated by semicolons', s.tabs.join('; ')), f('entry_year', 'Fall entry year', s.entry_year)));
  row.append(el('button', { type: 'button', class: 'danger', textContent: 'Remove spreadsheet', onclick: () => row.remove() }));
  return row;
}
$('settings').onclick = () => { $('sheetDialog').querySelector('.error').textContent = ''; $('sheetRows').replaceChildren(...S.sheets.map(sheetRow)); $('sheetDialog').showModal(); };
$('sheetAdd').onclick = () => $('sheetRows').append(sheetRow());
$('sheetSave').onclick = async () => {
  const sheets = [...$('sheetRows').children].map((r) => Object.fromEntries([...r.querySelectorAll('input')].map((i) => [i.name, i.value])));
  try { await api('sheets', { sheets }); catalog = null; $('sheetDialog').close(); await load(); say('Spreadsheets saved. Refresh to read them.'); } catch (e) { fail('sheetDialog', e); }
};
$('add').onclick = $('add2').onclick = showAdd;
$('search').oninput = showResults;
$('search').onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); $('results').querySelector('button')?.focus(); } };
$('addTyped').onclick = () => addProgram($('newUni').value, $('newProg').value);
for (const id of ['newUni', 'newProg']) $(id).onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); $('addTyped').click(); } };
for (const id of ['eUni', 'eProg', 'eAlso', 'eInvite', 'eOffer', 'eDeadline']) $(id).onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); $('dSave').click(); } };
$('clear').onclick = () => {
  const n = view === 'checklist' ? S.checklist.length : shown().length, others = TABS.filter((v) => NAMES[v] && v !== view).map((v) => NAMES[v]);
  $('clearText').textContent = `This removes ${n === 1 ? 'the 1 program' : `all ${n} programs`} from ${NAMES[view]}${view === 'checklist' ? ', along with everything you checked off' : ''}. ${others.join(' and ')} won’t change.`;
  $('clearDialog').querySelector('.error').textContent = ''; $('clearDialog').showModal();
};
$('clearYes').onclick = async () => {
  try { await api('clear', { section: view }); $('clearDialog').close(); await load(); say(`Cleared ${NAMES[view]}.`, true); } catch (e) { fail('clearDialog', e); }
};
$('examples').onclick = () => run(() => api('examples', { mine: view === 'checklist', kind: view }));
$('refresh').onclick = () => run(() => api('refresh'));
$('save').onclick = () => saveImage().catch(say);
$('undo').onclick = () => { $('notice').hidden = true; run(() => api('undo')); };
$('rejections').onchange = drawChart;
TABS.forEach((v, i) => {
  $('tab-' + v).onclick = () => show(v);
  $('tab-' + v).onkeydown = (e) => { const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (step) { e.preventDefault(); show(TABS[(i + step + TABS.length) % TABS.length], true); } };
});
$('checkFill').onclick = async () => {
  let added = 0;
  for (const p of S.programs) { try { await api('check_add', { university: p.university, program: p.program, from_charts: true }); added++; } catch { /* already there */ } }
  await run(async () => {}); say(added ? `Added ${added} program${added > 1 ? 's' : ''} to Your Programs.` : 'Every program on the charts is already in Your Programs.');
};
new ResizeObserver(() => { if (S && !$("full").hidden) drawChart(); }).observe($('full'));
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => S && drawChart());
load().then(() => {
  stayConnected();
  const seen = {};
  for (const v of TABS) { show(v); seen[v] = v === 'about' ? $('about').innerText.length : v === 'checklist' ? document.querySelectorAll('.check').length : document.querySelectorAll('#chart [data-mark]').length; }
  show('about');
  return api('drawn', { landing: view, rows: $('rows').children.length, ...seen, logo: document.querySelector('.brand img').naturalWidth });
}).catch(say);

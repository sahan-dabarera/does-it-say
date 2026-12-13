const $ = i => document.getElementById(i);
const el = (t, p = {}, ...kids) => { const e = Object.assign(document.createElement(t), p); e.append(...kids.filter(k => k != null && k !== false)); return e; };
const aria = (e, k, v) => { e.setAttribute('aria-' + k, v); return e; };
const store = (k, v) => { try { if (v === undefined) return JSON.parse(localStorage.getItem(k)); localStorage.setItem(k, JSON.stringify(v)); } catch { return null; } };
const plural = (n, one, many = one + 's') => `${n} ${n == 1 ? one : many}`;
const name = location.pathname.startsWith('/p/') ? decodeURIComponent(location.pathname.split('/')[2]) : null;
const page = tab => `/p/${encodeURIComponent(name)}/${tab}`;
const at = path => `/api/${encodeURIComponent(name)}/${path}`;

async function answer(r) {
  const j = await r.json().catch(() => null);
  if (!r.ok) throw Object.assign(new Error(typeof j?.detail == 'string' ? j.detail : `Request failed (${r.status})`), {status: r.status});
  return j;
}
const post = async (url, body) => answer(await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)}));
const api = async (path, body) => body === undefined ? answer(await fetch(at(path))) : post(at(path), body);
const send = async (url, file, type, extra = {}) => answer(await fetch(url, {method: 'POST', body: file,
  headers: {'Content-Type': type, 'X-Filename': encodeURIComponent(file.name), ...extra}}));

let toastTimer;
function toast(text, ms = 5000) { $('toast').textContent = text; clearTimeout(toastTimer); toastTimer = setTimeout(() => $('toast').textContent = '', ms); }
const guard = f => async (...a) => { try { return await f(...a); } catch (e) { console.error(e); toast(e.message == 'Failed to fetch' ? 'The app is not running. Start it again with start.bat.' : e.message, 8000); } };

// a label that accepts dropped or chosen files
function dropArea(label, take) {
  const input = label.querySelector('input');
  input.onchange = () => { const f = [...input.files]; input.value = ''; if (f.length) take(f); };
  label.ondragover = e => { e.preventDefault(); label.classList.add('over'); };
  label.ondragleave = () => label.classList.remove('over');
  label.ondrop = e => { e.preventDefault(); e.stopPropagation(); label.classList.remove('over'); const f = [...e.dataTransfer.files]; if (f.length) take(f); };
}
// a file dropped beside the area must not make the browser leave the page
addEventListener('dragover', e => e.preventDefault());
addEventListener('drop', e => e.preventDefault());

function clock(t) {
  const d = new Date(t * 1000), today = d.toDateString() == new Date().toDateString();
  return d.toLocaleString([], {...(!today && {weekday: 'short'}), hour: '2-digit', minute: '2-digit'});
}
const finished = j => j.papers.filter(p => p.state == 'done' || p.state == 'failed').length;
function jobText(j) {
  if (!j.active) return '';
  if (j.kind == 'prepare') return 'Reading the thesis';
  if (j.stopping) return 'Stopping after this paper';
  if (j.kind == 'download') return `Looking for free copies: ${finished(j)} of ${j.papers.length} papers done`;
  return j.state == 'waiting' ? `Usage limit reached. Continues at ${clock(j.resume_at + 60)}` : `Analysing: ${finished(j)} of ${j.papers.length} papers done`;
}
function header(tab, ...extra) {
  const nav = el('nav', {}, ...[['thesis', 'Thesis'], ['sources', 'Sources'], ['review', 'Review'], ['report', 'Report']].map(([t, text]) => {
    const a = el('a', {href: page(t), textContent: text}); if (t == tab) aria(a, 'current', 'page'); return a; }));
  aria(nav, 'label', 'Sections');
  $('top').replaceChildren(el('a', {href: '/', textContent: 'All theses'}), el('span', {className: 'name', textContent: name, title: name}), nav, ...extra);
  document.title = `${name} – ${tab[0].toUpperCase() + tab.slice(1)}`;
}

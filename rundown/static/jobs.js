// Links being summarized in the background: one list, on the board and on the paste page.
// A link shows here the moment it is pasted; the server is told and asked about it behind that.
// Kept in this browser, so it survives a reload and moving between the two pages.
window.Jobs = (() => {
  const KEY = 'rundown-jobs', EVERY = 5000;
  const SAYS = { sending: 'Queued', fetching: 'Getting the transcript', writing: 'Writing the summary', done: 'Summary ready' };
  const sending = new Set(); // asked by this page, not answered yet
  let box, open, changed = () => {}, timer = null;

  function load() {
    try { const l = JSON.parse(localStorage.getItem(KEY) || '[]'); return Array.isArray(l) ? l : []; } catch (e) { return []; }
  }
  function store(list) {
    localStorage.setItem(KEY, JSON.stringify(list));
    render();
  }
  function patch(id, news) {
    const list = load(), job = list.find(j => j.id === id);
    if (!job) return; // taken off the list meanwhile
    const before = job.state;
    if (Object.keys(news).every(k => job[k] === news[k])) return; // a redraw would take the focus off its buttons
    Object.assign(job, news);
    store(list);
    if (job.state !== before) changed(job, before);
  }
  function drop(id) { store(load().filter(j => j.id !== id)); }

  async function call(path, body) {
    const key = localStorage.getItem('rundown-key') || '';
    const init = { headers: key ? { 'X-API-Key': key } : {} };
    if (body) {
      init.method = 'POST';
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(body);
      init.keepalive = true; // survives leaving the page
    }
    return (await fetch(path, init)).json();
  }

  function add(id, strategy) {
    const old = load().find(j => j.id === id);
    store([{ id, strategy: strategy || 'auto', title: old ? old.title : '', state: 'sending' }, ...load().filter(j => j.id !== id)]);
    return send(id);
  }
  // Resolves to the server's answer. Asking twice is harmless: it knows what it is working on.
  async function send(id) {
    const job = load().find(j => j.id === id);
    if (!job || sending.has(id)) return null;
    sending.add(id);
    let j;
    try { j = await call('/api/wl/run', { url: id, strategy: job.strategy }); }
    catch (e) { j = { ok: false, message: "Couldn't reach Rundown." }; }
    sending.delete(id);
    // Too many at once: it stays queued, and look() asks again.
    if (j.error !== 'rate_limited') patch(id, j.ok ? news(j) : { state: 'failed', message: j.message || 'The server said no.' });
    follow();
    return j;
  }

  function news(j) { return { state: j.state, message: j.message, title: j.title, transcript: j.transcript }; }
  function unfinished() { return load().filter(j => j.state !== 'done' && j.state !== 'failed' && !sending.has(j.id)); }
  function follow() {
    clearTimeout(timer);
    timer = unfinished().length ? setTimeout(look, EVERY) : null;
  }
  async function look() {
    const ids = unfinished().map(j => j.id);
    if (ids.length && !document.hidden) {
      try {
        const j = await call('/api/wl/run?' + ids.map(id => 'id=' + id).join('&'));
        const unsent = [];
        (j.jobs || []).forEach(now => {
          if (sending.has(now.id)) return;
          if (now.state === 'none') unsent.push(now.id); else patch(now.id, news(now));
        });
        // The page was left before they were sent, or the server restarted: queued means queued, so ask again.
        for (const id of unsent) {
          const said = await send(id);
          if (said && said.error === 'rate_limited') break;
        }
      } catch (e) { /* the server is away for a moment: keep asking */ }
    }
    follow();
  }

  const style = document.createElement('style');
  style.textContent = `
    .jobs { display: flex; flex-wrap: wrap; gap: 8px; }
    .jobs[hidden] { display: none; }
    .job { flex: 0 1 440px; min-width: 0; display: flex; align-items: center; gap: 12px; padding: 8px 12px 8px 8px; border-radius: 12px; background: var(--paper); font-size: 14px; }
    .job img { flex: none; width: 80px; aspect-ratio: 16/9; object-fit: cover; border-radius: 7px; background: var(--raised); }
    .job div { flex: 1; min-width: 0; }
    .job b { display: block; font-size: 15px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .job span { color: var(--grey); overflow-wrap: anywhere; }
    .job.failed span { color: var(--red-text); }
    .job button { flex: none; height: 40px; min-width: 40px; padding: 0 14px; border: 1px solid var(--edge); border-radius: 20px; background: transparent; color: inherit; font-size: 14px; font-weight: 600; white-space: nowrap; cursor: pointer; }
    .job button:hover { border-color: var(--ink); }
    @media (max-width: 619px) { .job { flex: 1 1 100%; } }`;
  document.head.append(style);

  function render() {
    const list = load();
    box.hidden = !list.length;
    box.replaceChildren(...list.map(job => {
      const row = document.createElement('div'), img = document.createElement('img'), text = document.createElement('div');
      row.className = 'job ' + job.state;
      img.src = 'https://i.ytimg.com/vi/' + job.id + '/mqdefault.jpg';
      img.alt = '';
      const title = document.createElement('b'), says = document.createElement('span');
      title.textContent = job.title || 'youtu.be/' + job.id;
      says.textContent = job.state === 'failed' ? 'No summary: ' + job.message : SAYS[job.state] || '';
      text.append(title, says);
      row.append(img, text);
      const button = (label, act, name) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.textContent = label;
        if (name) b.setAttribute('aria-label', name);
        b.onclick = act;
        row.append(b);
      };
      if (job.state === 'done') button('Read it', () => open(job.id));
      if (job.state === 'failed') button('Try again', () => add(job.id, job.strategy));
      if (job.state === 'done' || job.state === 'failed') button('×', () => drop(job.id), 'Take it off this list');
      return row;
    }));
  }

  // box: where the list goes. open(id): show that summary. changed(job, before): its state is a new one.
  function start(opts) {
    box = opts.box; open = opts.open;
    if (opts.changed) changed = opts.changed;
    window.addEventListener('storage', e => { if (e.key === KEY) { render(); follow(); } });
    document.addEventListener('visibilitychange', () => { if (!document.hidden) look(); });
    render();
    if (unfinished().length) look();
  }
  // It was opened, from here or from the list: nothing left to say about it.
  function opened(id) { if (load().some(j => j.id === id && j.state === 'done')) drop(id); }

  return { start, add, drop, opened };
})();

// A Rundown button beside Subscribe. It runs the video through your own Rundown, the same as
// pasting its link there, and shows the summary above the comments.
(() => {
  const EVERY = 5000;
  const SAYS = { none: 'Queued', fetching: 'Getting the transcript', writing: 'Writing the summary' };
  const LABEL = 'Rundown';

  // -- drawing: elements only, never HTML from a string -------------------------------
  function el(tag, props, ...kids) {
    const e = Object.assign(document.createElement(tag), props);
    e.append(...kids.filter(k => k != null && k !== ''));
    return e;
  }
  // Its own shadow root, so YouTube's styles and ours stay apart.
  function island(css) {
    const host = el('div'), root = host.attachShadow({ mode: 'open' });
    root.append(el('style', { textContent: TOKENS + css }));
    return { host, root };
  }
  // The board's YouTube-grey colours (wl.html), and a light set for a light YouTube.
  const TOKENS = `
    :host { --paper: #F2F2F2; --ink: #0F0F0F; --grey: #606060; --line: #D9D9D9; --fill: #0F0F0F; --onfill: #FFF; --red: #C8322B; --onred: #FFF5F0; --link: #A32620; }
    :host-context(html[dark]) { --paper: #1A1A1A; --ink: #E6E6E6; --grey: #A5A5A5; --line: #333; --fill: #D4D4D4; --onfill: #141414; --link: #F08A82; }
    * { box-sizing: border-box; margin: 0; }
    button { font: inherit; color: inherit; border: 0; cursor: pointer; }
    :focus-visible { outline: 2px solid var(--link); outline-offset: 2px; }`;

  const pill = island(`
    :host { flex: none; margin-left: 8px; }
    button { height: 40px; padding: 0 16px; border-radius: 20px; background: var(--paper); color: var(--ink); font: 500 14px/40px Roboto, Arial, sans-serif; white-space: nowrap; }
    button:hover { background: var(--line); }`);
  const button = el('button', { type: 'button', textContent: LABEL, onclick: press });
  pill.root.append(button);

  const panel = island(`
    :host { display: block; margin: 0 0 24px; scroll-margin-top: 72px; }
    .card { padding: 20px 24px; border-radius: 12px; background: var(--paper); color: var(--ink); font: 17px/1.65 Roboto, Arial, sans-serif; overflow-wrap: break-word; }
    .in { max-width: 760px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }
    .bar { display: flex; align-items: center; gap: 14px; }
    .says { flex: 1; min-width: 0; font-size: 15px; line-height: 1.45; color: var(--grey); }
    .says strong { display: block; font-size: 17px; color: var(--ink); }
    .small { flex: none; padding: 6px 12px; border-radius: 16px; background: none; color: var(--grey); font-size: 14px; line-height: 20px; }
    .small:hover { background: var(--line); color: var(--ink); }
    .grade { flex: none; display: grid; place-items: center; width: 40px; height: 40px; border-radius: 9px; font-size: 20px; font-weight: 700; box-shadow: inset 0 0 0 1.5px var(--grey); }
    .S { background: var(--red); color: var(--onred); box-shadow: none; }
    .A { background: var(--fill); color: var(--onfill); box-shadow: none; }
    .lede { font-size: 20px; line-height: 1.45; font-weight: 500; }
    h3 { margin-top: 8px; font-size: 18px; line-height: 1.35; }
    ul { padding-left: 20px; } li + li { margin-top: 10px; }
    a { color: var(--link); }
    .time { padding: 1px 8px; border-radius: 6px; background: var(--fill); color: var(--onfill); font-size: 14px; font-weight: 700; }
    .form { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 10px 28px; padding-top: 18px; border-top: 1px solid var(--line); font-size: 14px; line-height: 20px; }
    .row { display: flex; align-items: center; gap: 4px; }
    .row span { flex: none; width: 68px; color: var(--grey); }
    .row button { flex: 1; height: 36px; padding: 0 4px; border-radius: 8px; background: var(--line); font-weight: 500; white-space: nowrap; }
    .row button:hover { box-shadow: inset 0 0 0 1.5px var(--grey); }
    .row button[aria-pressed=true] { background: var(--fill); color: var(--onfill); }
    .end { grid-column: 1 / -1; display: flex; align-items: center; justify-content: flex-end; gap: 14px; color: var(--link); }
    .finish { height: 40px; padding: 0 24px; border-radius: 20px; background: var(--fill); color: var(--onfill); font-weight: 500; }
    .finish:disabled { background: none; color: var(--grey); cursor: default; }`);
  const box = el('div', { className: 'in' });
  panel.root.append(el('div', { className: 'card' }, box));

  // -- the summary file (markdown) ----------------------------------------------------
  const time = s => [Math.floor(s / 3600), Math.floor(s % 3600 / 60), s % 60]
    .filter((n, i) => i || n).map((n, i) => i ? String(n).padStart(2, '0') : n).join(':');
  const seconds = t => t.split(':').reduce((n, x) => n * 60 + +x, 0);

  const INLINE = /`?\[(\d+:[\d:]+)\s*[-–]\s*\d+:[\d:]+\]`?(?!\()|`([^`]+)`|\[([^\]]+)\]\(([^)]+)\)|\*\*([^*]+)\*\*|\*([^*]+)\*/g;
  function inline(text, parts) {
    const out = [];
    let at = 0;
    for (const m of text.matchAll(INLINE)) {
      out.push(text.slice(at, m.index));
      at = m.index + m[0].length;
      if (m[1]) {
        const p = parts.find(x => x.start === seconds(m[1])); // only a part the server passed is a button
        out.push(p ? el('button', { type: 'button', className: 'time', onclick: () => play(p.start) }, time(p.start) + ' to ' + time(p.end)) : m[0]);
      } else if (m[2]) out.push(el('code', {}, m[2]));
      else if (m[3]) out.push(/^https?:\/\//i.test(m[4]) ? el('a', { href: m[4], target: '_blank', rel: 'noopener' }, ...inline(m[3], parts)) : m[3]);
      else if (m[5]) out.push(el('strong', {}, ...inline(m[5], parts)));
      else out.push(el('em', {}, ...inline(m[6], parts)));
    }
    return [...out, text.slice(at)];
  }
  // What to read: without the title line on top and the RATINGS data at the end (the last ```json
  // block, as in server.py), and without the parts to watch where there is nothing to see or all of it is.
  function story(raw, post) {
    const end = Math.max(raw.lastIndexOf('\n```json'), 0) || raw.length;
    const lines = raw.slice(0, end).trimEnd().replace(/\n(#+ *|\*\*)RATINGS(\*\*)?$/i, '').replace(/^\*\*[^*]+\*\*[^\n]*\n+/, '').split('\n');
    const noParts = post.watch_whole || post.watch_need === 'unnecessary', parts = noParts ? [] : post.watch_parts || [];
    const out = [];
    let open = null, skip = false; // open: the paragraph or list the next line may belong to
    for (const line of lines.map(l => l.trim())) {
      const head = /^(?:#{1,6}\s+(.*)|\*\*([^*]+)\*\*)$/.exec(line), item = /^[-*]\s+(.*)$/.exec(line);
      if (head) skip = noParts && /^worth watching yourself$/i.test(head[1] || head[2]);
      if (skip) continue;
      if (!line) open = null;
      else if (head) { // "One more thing: <its own headline>" shows only the headline, as on the board
        out.push(el('h3', {}, ...inline((head[1] || head[2]).replace(/^one more thing(:\s*|$)/i, '') || 'Beyond the video', parts)));
        open = null;
      }
      else if (item) {
        if (!open || open.tagName !== 'UL') out.push(open = el('ul'));
        open.append(el('li', {}, ...inline(item[1], parts)));
      } else if (open) (open.lastElementChild && open.tagName === 'UL' ? open.lastElementChild : open).append(' ', ...inline(line, parts));
      else out.push(open = el('p', {}, ...inline(line, parts)));
    }
    return out;
  }
  function play(at) {
    window.scrollTo({ top: 0, behavior: 'smooth' });
    seek(at, video);
  }
  let waiting; // the last time asked for wins
  function seek(at, id) {
    clearTimeout(waiting);
    if (id !== video) return;
    // An ad plays in the same element: the jump waits until it is over.
    if (document.querySelector('#movie_player.ad-showing')) { waiting = setTimeout(seek, 500, at, id); return; }
    const player = document.querySelector('#movie_player video');
    player.currentTime = at;
    player.play().catch(() => {}); // another video was opened meanwhile
  }

  // -- what the panel shows -----------------------------------------------------------
  function hide() { run = null; repaint = () => {}; sendAll(); panel.host.remove(); rest(); }
  // Nothing shown: the plain button, or word of a review that didn't save. It goes up again at the next press or leaving.
  function rest() {
    const lost = [...drafts.values()].find(d => d.why);
    button.textContent = lost ? 'Review not saved' : LABEL;
    button.title = lost ? lost.title + ': ' + lost.why : '';
  }
  function show(label, ...what) {
    button.textContent = label;
    button.title = '';
    box.replaceChildren(...what);
    place();
  }
  function small(label, onclick) { return el('button', { type: 'button', className: 'small', onclick }, label); }
  function bar(says, grade, again) {
    return el('div', { className: 'bar' }, grade, el('div', { className: 'says', role: 'status' }, ...says), again, small('Hide', hide));
  }
  function working(text) { show(text + '…', bar([text + '… You can carry on, it shows up here.'])); }
  function failed(why) {
    show('No summary', bar([el('strong', {}, 'No summary'), why], null, small('Try again', start)));
  }
  function summary(v, raw) {
    const p = v.post || {}, whole = v.duration_s ? Math.max(1, Math.round(v.duration_s / 60)) + ' min' : '';
    const watch = p.watch_need === 'essential' || (v.user_mode || p.mode || v.mode) === 'watch', read = p.read_min ? p.read_min + ' min' : '';
    const does = watch ? ['Watch it', whole] : p.watch_need === 'adds' ? ['Read it, then watch', whole] : ['Read it', read];
    const why = [p.watch_why && 'On screen: ' + p.watch_why, p.title_answer && 'The title: ' + p.title_answer].filter(Boolean);
    show('Read summary',
      bar([el('strong', {}, does.filter(Boolean).join(', ')), ...why.map(w => el('div', {}, w))],
        p.grade && el('span', { className: 'grade ' + p.grade, title: "Claude's grade" }, p.grade)),
      p.expect ? el('p', { className: 'lede' }, p.expect) : '', ...story(raw, p), form(v));
  }

  // -- your review: the board's form (wl.html) without the note -------------------------
  // Taps stay on the page and go up together, at Finish or when the video or the tab is left. Only what was
  // touched goes: a score dragged to 3.5 on the board has no button here and must survive.
  const MIDPOINT = { S: 88, A: 70, B: 50, C: 32, D: 15 }; // wl.html GRADE_MIDPOINT
  const drafts = new Map(); // video -> { title, rate, review, why }: not saved yet, and why not if it was tried
  let saves = Promise.resolve(), repaint = () => {};
  // One after the other, each taking the draft when its turn comes, so an older answer can't land last.
  function send(id) {
    return saves = saves.then(async () => {
      const d = drafts.get(id);
      if (!d) return;
      drafts.delete(id);
      const said = await ask('save', id, d);
      if (!said.ok) {
        const now = drafts.get(id) || {}; // tapped meanwhile: newer
        drafts.set(id, { title: d.title, why: said.message || 'Rundown said no.', rate: { ...d.rate, ...now.rate }, review: { ...d.review, ...now.review } });
      }
      repaint();
      if (!run) rest();
    });
  }
  function sendAll() { [...drafts.keys()].forEach(send); }
  document.addEventListener('visibilitychange', () => { if (document.hidden) sendAll(); });

  function form(v) {
    const unsaved = drafts.get(v.id); // it failed to save before, and the summary was opened again
    if (unsaved) { Object.assign(v, unsaved.rate); Object.assign(v.eval, unsaved.review); v.watched = v.watched || !!unsaved.review.watched; }
    let via = v.eval.consumed_via || (v.watched ? null : 'gisted'), finishing = false;
    const has = k => via === k || via === 'both';
    const scored = () => ['enjoyment', 'interest', 'utility'].some(f => v.eval[f] != null);
    // How it was finished goes with everything: a review without it lands in the board's Backfill.
    function hold(review, rate) {
      const d = drafts.get(v.id) || { title: v.title, rate: {}, review: {} }, sent = { ...(via && (!rate || rate.rating) && { consumed_via: via }), ...review };
      Object.assign(d.rate, rate); Object.assign(v, rate);
      Object.assign(d.review, sent); Object.assign(v.eval, sent);
      drafts.set(v.id, d);
    }
    const marks = [];
    function row(label, options, pressed, tap) {
      return el('div', { className: 'row', role: 'group', ariaLabel: label }, el('span', {}, label), ...options.map(([value, text]) => {
        const b = el('button', { type: 'button', onclick: e => {
          if (e.detail > 1) return; // a double click would take its own answer back
          tap(value, pressed(value));
          paint();
        } }, text);
        marks.push(() => { b.ariaPressed = String(pressed(value)); });
        return b;
      }));
    }
    const pick = (label, field, options) => row(label, options, x => v.eval[field] === x, (x, was) => hold({ [field]: was ? null : x }));
    const five = [1, 2, 3, 4, 5].map(n => [n, String(n)]);
    const says = el('span', { role: 'status' }), done = el('button', { type: 'button', className: 'finish', onclick: finish });
    async function finish() {
      hold(v.watched ? {} : { watched: true }); // once: the server counts each one as another finish
      v.watched = finishing = true;
      paint();
      await send(v.id);
      finishing = false;
      paint();
    }
    function paint() {
      marks.forEach(m => m());
      const finished = v.watched && (finishing || !drafts.has(v.id));
      done.disabled = finished;
      done.textContent = finished ? '✓ Finished' : 'Finish';
      const { why } = drafts.get(v.id) || {};
      says.textContent = why && !finishing ? 'Not saved: ' + why : '';
    }
    repaint = paint;
    const all = el('section', { className: 'form', ariaLabel: 'Your review' },
      // A guess from before reading is not your grade: it shows as nothing pressed, and the server keeps it.
      row('Grade', Object.keys(MIDPOINT).map(g => [g, g]), g => v.rating === g && (v.stage === 'post' || scored()),
        (g, was) => hold({}, { rating: was ? null : g, user_score: was ? null : MIDPOINT[g], stage: 'post' })),
      pick('Enjoy', 'enjoyment', five), pick('Learn', 'interest', five), pick('Use', 'utility', five),
      pick('Summary', 'watch_need', [['gist-was-enough', 'Enough'], ['watch-added', 'Video adds'], ['watch-essential', 'Must watch']]),
      row('How', [['gisted', 'Read it'], ['watched', 'Watched it']], has, k => {
        const read = has('gisted') !== (k === 'gisted'), seen = has('watched') !== (k === 'watched');
        via = read && seen ? 'both' : read ? 'gisted' : seen ? 'watched' : null;
        // By itself it is no review yet: it goes with the first answer or Finish.
        if (v.watched || drafts.has(v.id) || Object.values(v.eval).some(x => x != null)) hold({ consumed_via: via });
      }),
      el('div', { className: 'end' }, says, done));
    paint();
    return all;
  }

  // -- running it ---------------------------------------------------------------------
  let video = null; // the one this page is on
  let run = null;   // the button press being shown; a newer one, Hide or another video replaces it

  async function ask(what, id, body) {
    try { return await chrome.runtime.sendMessage({ ask: what, id, body }); }
    catch (e) { return { ok: false, message: 'The Rundown extension was updated. Reload this page.' }; }
  }
  function toPanel() { panel.host.scrollIntoView({ behavior: 'smooth' }); }
  function press() { place(); if (run) toPanel(); else { sendAll(); start(); } }

  async function start() {
    const mine = run = { id: video };
    working(SAYS.none);
    let next = 'run', first = true;
    for (;;) {
      const said = await ask(next, mine.id);
      if (run !== mine) return;
      const now = said.ok && next === 'state' ? said.jobs[0] : said;
      if (now.ok && now.state === 'done') break;
      // Once it is under way, a server that is away for a moment is asked again.
      if (now.ok ? now.state === 'failed' : next === 'run' || !['away', 'rate_limited'].includes(now.error)) { failed(now.message); return; }
      if (now.ok) working(SAYS[now.state]);
      else if (now.error === 'away') show('Waiting for Rundown…', bar([now.message + ' Still trying.']));
      next = now.state === 'none' ? 'run' : 'state'; // none: the server restarted and forgot it
      first = false;
      await new Promise(r => setTimeout(r, EVERY));
      if (run !== mine) return;
    }
    await saves; // a review just sent must be in what is read
    const got = await ask('read', mine.id);
    if (run !== mine) return;
    if (!got.ok) { failed(got.message || "The summary couldn't be read."); return; }
    summary(got.video, got.gist);
    if (first) toPanel(); // it was there already; after a wait, the page stays where you are
  }

  // YouTube changes video without loading a page, and redraws as it likes: look twice a second.
  function place() {
    const id = location.pathname === '/watch' ? new URLSearchParams(location.search).get('v') : null;
    if (id !== video) { video = id; hide(); }
    if (!id) return;
    const owner = document.querySelector('ytd-watch-metadata #top-row #owner');
    if (owner && pill.host.parentNode !== owner) owner.append(pill.host);
    if (!run) return;
    const comments = document.querySelector('#below ytd-comments#comments');
    if (comments ? comments.previousElementSibling !== panel.host : !panel.host.isConnected) {
      if (comments) comments.before(panel.host);
      else document.querySelector('ytd-watch-metadata')?.after(panel.host);
    }
  }
  place();
  setInterval(place, 500);
})();

// Your Watch Later and Rundown. While a YouTube page is open it sends new adds to Rundown;
// the server says when a read is due and when it has read enough (rundown/wlsync.py). When
// you open the list itself, it takes off what you've finished and graded, and what you said Remove for.
// Both use the login the browser already has and open no video, so nothing lands in your history.
(() => {
  const LIST = 'WL';
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const tell = (ask, body) => chrome.runtime.sendMessage({ ask, body });
  let busy = false;

  class Refused extends Error {} // YouTube saying no: the server stays away for hours

  async function get(url, init) {
    // A redirect from here is YouTube's "are you a robot" page as far as we care.
    const r = await fetch(url, { credentials: 'include', redirect: 'manual', ...init });
    if (r.type === 'opaqueredirect' || r.status === 429 || r.status === 403) throw new Refused('YouTube refused the read');
    if (!r.ok) throw new Error('YouTube answered ' + r.status);
    return r;
  }

  // The videos in the list's own rows, in order, and the token for the next 100. A row counts
  // only if its link plays it from this list, so a suggestion on the same page never does.
  function rows(data) {
    const ids = [];
    let next = null;
    const tokenIn = node => {
      if (!node || typeof node !== 'object') return null;
      if (typeof node.continuationCommand?.token === 'string') return node.continuationCommand.token;
      return Object.values(node).reduce((found, n) => found || tokenIn(n), null);
    };
    const inList = node => JSON.stringify(node || '').includes('"playlistId":"' + LIST + '"');
    const idOf = item => {
      const old = item.playlistVideoRenderer, now = item.lockupViewModel;
      if (old) return inList(old.navigationEndpoint) ? old.videoId : null;
      if (now) return /VIDEO/.test(now.contentType) && inList(now.rendererContext) ? now.contentId : null;
      return null;
    };
    (function walk(node) {
      if (Array.isArray(node)) {
        const here = node.map(n => n && idOf(n)).filter(Boolean);
        if (here.length) {
          ids.push(...here);
          next = next || tokenIn(node.find(n => n.continuationItemRenderer || n.continuationItemViewModel));
          return;
        }
      }
      if (node && typeof node === 'object') Object.values(node).forEach(walk);
    })(data);
    return { ids, next };
  }

  async function first() {
    const html = await (await get('/playlist?list=' + LIST)).text();
    const data = /(?:var ytInitialData|window\["ytInitialData"\]) = (\{.*?\});<\/script>/s.exec(html);
    const set = name => (new RegExp('"' + name + '":"?([^",}]+)').exec(html) || [])[1];
    if (LIST === 'WL' && set('LOGGED_IN') !== 'true') throw new Error('you are not signed in to YouTube');
    if (!data) throw new Error("couldn't find the list on YouTube's page");
    const you = {
      version: set('INNERTUBE_CLIENT_VERSION'),
      user: set('SESSION_INDEX') || '0',
      page: set('DELEGATED_SESSION_ID'), // a brand account
    };
    return { ...rows(JSON.parse(data[1])), you };
  }

  // A request the page itself makes, signed the way the page signs it.
  async function ask(path, you, body) {
    const headers = { 'Content-Type': 'application/json' };
    const sid = /(?:^|; )(?:SAPISID|__Secure-3PAPISID)=([^;]+)/.exec(document.cookie);
    if (sid) {
      const at = Math.floor(Date.now() / 1000);
      const hash = await crypto.subtle.digest('SHA-1', new TextEncoder().encode(at + ' ' + sid[1] + ' ' + location.origin));
      headers.Authorization = 'SAPISIDHASH ' + at + '_' + [...new Uint8Array(hash)].map(b => b.toString(16).padStart(2, '0')).join('');
      headers['X-Goog-AuthUser'] = you.user;
      if (you.page) headers['X-Goog-PageId'] = you.page;
    }
    const r = await get('/youtubei/v1/' + path + '?prettyPrint=false', {
      method: 'POST', headers,
      body: JSON.stringify({ context: { client: { clientName: 'WEB', clientVersion: you.version } }, ...body }),
    });
    return r.json();
  }

  // The next 100, as the page asks for them when you scroll.
  const more = async (token, you) => rows(await ask('browse', you, { continuation: token }));

  // Takes off the list what the server says to, one at a time, until it has nothing left to try.
  // One YouTube won't remove stays waiting and the rest go on; two in a row and it stops.
  async function clear() {
    let you = null, inARow = 0;
    const failed = new Set();
    while (inARow < 2) {
      const id = (await tell('leavingNext')).ids?.find(v => !failed.has(v));
      if (!id) return;
      you = you || (await first()).you;
      let gone = false;
      try {
        const said = await ask('browse/edit_playlist', you,
          { playlistId: LIST, actions: [{ action: 'ACTION_REMOVE_VIDEO_BY_VIDEO_ID', removedVideoId: id }] });
        gone = said.status === 'STATUS_SUCCEEDED';
      } catch (e) {
        if (e instanceof Refused) throw e;
      }
      if (!gone) { failed.add(id); inARow++; }
      else if (!(await tell('leavingDone', { id })).ok) return; // not noted: asking again would give the same one
      else inARow = 0;
      await sleep(1500 + Math.random() * 2000);
    }
  }

  async function read() {
    let page = await first();
    const ids = [], you = page.you;
    for (;;) {
      if (!page.ids.length) throw new Error('read no videos off the list');
      ids.push(...page.ids);
      const said = await tell('syncSend', { ids, end: !page.next });
      if (!said.more) return; // taken, or the server has noted why not
      await sleep(1500 + Math.random() * 2000);
      page = await more(page.next, you);
    }
  }

  async function look() {
    if (busy) return;
    busy = true;
    try {
      if ((await tell('syncDue')).due) {
        try { await read(); }
        catch (e) { await tell('syncSend', { error: e.message, throttled: e instanceof Refused }); }
      }
    } catch (e) {
      clearInterval(timer); // the extension was reloaded: this copy of the script is done
    }
    busy = false;
  }

  // YouTube changes page without loading one, so look at the address: each arrival on the list, once.
  let at = '', clearing = false;
  async function arrived() {
    if (clearing || location.href === at) return;
    at = location.href;
    if (location.pathname !== '/playlist' || new URLSearchParams(location.search).get('list') !== LIST) return;
    clearing = true;
    try {
      try { await clear(); }
      catch (e) { // a refusal holds everything off for hours; anything else just stays under "to be removed"
        if (e instanceof Refused) await tell('syncSend', { error: e.message, throttled: true });
      }
    } catch (e) {
      clearInterval(watch); // the extension was reloaded: this copy of the script is done
    }
    clearing = false;
  }

  const timer = setInterval(look, 5 * 60 * 1000);
  const watch = setInterval(arrived, 1000);
  look();
  arrived();
})();

// Sends new adds on your Watch Later to Rundown, while a YouTube page is open. It reads
// the list page with the login the browser already has, and opens no video, so nothing
// lands in your history. The server says when a read is due and when it has read enough
// (rundown/wlsync.py).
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

  // The same request the page makes as you scroll, signed the way the page signs it.
  async function more(token, you) {
    const headers = { 'Content-Type': 'application/json' };
    const sid = /(?:^|; )(?:SAPISID|__Secure-3PAPISID)=([^;]+)/.exec(document.cookie);
    if (sid) {
      const at = Math.floor(Date.now() / 1000);
      const hash = await crypto.subtle.digest('SHA-1', new TextEncoder().encode(at + ' ' + sid[1] + ' ' + location.origin));
      headers.Authorization = 'SAPISIDHASH ' + at + '_' + [...new Uint8Array(hash)].map(b => b.toString(16).padStart(2, '0')).join('');
      headers['X-Goog-AuthUser'] = you.user;
      if (you.page) headers['X-Goog-PageId'] = you.page;
    }
    const r = await get('/youtubei/v1/browse?prettyPrint=false', {
      method: 'POST', headers,
      body: JSON.stringify({ context: { client: { clientName: 'WEB', clientVersion: you.version } }, continuation: token }),
    });
    return rows(await r.json());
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

  const timer = setInterval(look, 5 * 60 * 1000);
  look();
})();

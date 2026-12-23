// Reads transcripts off YouTube's own transcript panel, one video at a time, in a
// SIGNED-OUT browser: `edge_grab.py run` opens one and does all of this. Opening a
// video signed in puts it in the owner's history and recommendations, so it refuses.
// By hand: paste into a youtube.com/watch page in a guest window, then
// rundownGrab.run([ids from `edge_grab.py next`]); when state says "chunk done",
// rundownGrab.link('name.json') adds a download link for `edge_grab.py take`.
// It stops on the first sign of a bot check and never retries by itself.
// Edge may unload a hidden tab: paste again and run the same ids, it goes on.
(() => {
  const GAP = [15, 35];           // seconds between videos
  // Only the open panel: YouTube has two kinds, and a hidden one can still hold
  // the last video's lines.
  const OPEN = 'ytd-engagement-panel-section-list-renderer[visibility="ENGAGEMENT_PANEL_VISIBILITY_EXPANDED"] ';
  const SEG = OPEN + 'transcript-segment-view-model, ' + OPEN + 'ytd-transcript-segment-renderer';
  // After a few minutes hidden, a tab's chained timers fire once a minute, which
  // made a video take 5 minutes. A timer started from a message is not chained.
  // (YouTube's page rules block a worker.)
  const hops = [], line = new MessageChannel();
  line.port1.onmessage = () => hops.shift()();
  const sleep = async s => {
    await new Promise(r => { hops.push(r); line.port2.postMessage(0); });
    await new Promise(r => setTimeout(r, s * 1000));
  };
  const rand = (a, b) => a + Math.random() * (b - a);
  const player = () => document.querySelector('#movie_player');
  const resp = () => { try { return player().getPlayerResponse(); } catch (e) { return null; } };
  const until = async (fn, secs) => {
    for (let t = 0; t < secs * 2; t++) { const v = fn(); if (v) return v; await sleep(0.5); }
    return null;
  };
  const G = window.rundownGrab = { running: false, stop: false, state: 'idle', results: {}, log: [] };

  // Every result also goes into the browser's own storage for youtube.com, so an
  // unloaded tab loses one video, not the batch. rundownGrab.forget() empties it.
  const box = () => caches.open('rundown-grab');
  const loaded = (async () => {
    for (const r of await (await box()).matchAll()) { const x = await r.json(); G.results[x.id] = x; }
  })();
  G.forget = () => { G.results = {}; return caches.delete('rundown-grab'); };

  // Edge freezes a tab nobody touches: a run once stood still for 10 minutes. It
  // leaves alone a page that holds a lock or an open peer connection; this one is
  // to itself and nothing leaves the PC.
  (async () => {
    navigator.locks.request('rundown-run', () => new Promise(() => {}));
    const a = new RTCPeerConnection(), b = new RTCPeerConnection();
    a.onicecandidate = e => e.candidate && b.addIceCandidate(e.candidate);
    b.onicecandidate = e => e.candidate && a.addIceCandidate(e.candidate);
    G.awake = a.createDataChannel('awake'); G.peers = [a, b];
    await a.setLocalDescription(await a.createOffer()); await b.setRemoteDescription(a.localDescription);
    await b.setLocalDescription(await b.createAnswer()); await a.setRemoteDescription(b.localDescription);
  })();

  // Nothing should play out loud or run on: pause whatever starts.
  document.addEventListener('play', e => {
    if (G.running && e.target.tagName === 'VIDEO') { e.target.muted = true; e.target.pause(); }
  }, true);

  const readPanel = () => [...document.querySelectorAll(SEG)].map(el => {
    const ts = el.querySelector('.segment-timestamp, [class*="timestamp" i]');
    const tx = el.querySelector('span.ytAttributedStringHost, .segment-text');
    return { ts: ts ? ts.textContent.trim() : '', text: tx ? tx.textContent.trim() : '' };
  }).filter(s => s.text);
  const secs = ts => ts.split(':').reduce((n, x) => n * 60 + +x, 0);
  // Two transcripts in one always jump back to the start somewhere.
  const inOrder = segs => segs.every((s, i) => !i || secs(s.ts) >= secs(segs[i - 1].ts));
  const joined = segs => segs.map(s => s.text).join('\n');

  const find = (o, key, out = []) => {
    if (o && typeof o === 'object') for (const k in o) k === key ? out.push(o[k]) : find(o[k], key, out);
    return out;
  };
  const label = t => t?.simpleText || (t?.runs || []).map(r => r.text).join('');
  // Chapters and the most-replayed curve are only in the page's own data, not in
  // the player answer. Read it on arrival: YouTube empties the curve once used.
  function pageExtras(d) {
    const maps = find(d.playerOverlays, 'markersMap').flat();
    const own = maps.find(m => m.key === 'DESCRIPTION_CHAPTERS'), auto = maps.find(m => m.key === 'AUTO_CHAPTERS');
    const heat = find(d.frameworkUpdates, 'markersList').find(m => m.markerType === 'MARKER_TYPE_HEATMAP');
    return {
      chapters: find((own || auto)?.value, 'chapterRenderer')
        .map(c => ({ start: c.timeRangeStartMillis / 1000, title: label(c.title) })),
      chapters_auto: !own && !!auto,
      heatmap: (heat?.markers || []).map(m => [m.startMillis / 1000, m.intensityScoreNormalized]),
    };
  }
  const extras = {};
  const keep = d => { const v = d?.currentVideoEndpoint?.watchEndpoint?.videoId; if (v) extras[v] = pageExtras(d); };
  keep(window.ytInitialData);
  for (const v in extras) extras[v].heatmap = null;   // already emptied for the video that was open
  document.addEventListener('yt-page-data-fetched', e => keep(e.detail?.pageData?.response));

  async function grab(id) {
    const before = joined(readPanel()), old = JSON.stringify(resp());
    if ((resp()?.videoDetails?.videoId) !== id) {
      document.querySelector('ytd-app').dispatchEvent(new CustomEvent('yt-navigate', {
        bubbles: true, composed: true, detail: { endpoint: {
          commandMetadata: { webCommandMetadata: { url: '/watch?v=' + id, webPageType: 'WEB_PAGE_TYPE_WATCH', rootVe: 3832 } },
          watchEndpoint: { videoId: id } } } }));
    }
    const out = { id };
    const r = await until(() => {
      const x = resp();
      if (!x || !location.search.includes(id)) return null;
      if (x.videoDetails?.videoId === id) return x;
      // A blocked or missing video carries no videoDetails, only a reason. It
      // must be a new answer: the last video's can outlive the URL change.
      return !x.videoDetails && x.playabilityStatus && x.playabilityStatus.status !== 'OK'
        && JSON.stringify(x) !== old ? x : null;
    }, 30);
    if (document.querySelector('iframe[src*="recaptcha"]')) return { ...out, status: 'blocked', note: 'captcha page' };
    if (!r) return { ...out, status: 'error', note: 'page did not load' };
    const p = r.playabilityStatus || {}, d = r.videoDetails || {};
    const m = r.microformat?.playerMicroformatRenderer || {};
    Object.assign(out, { title: d.title || '', channel: d.author || '', duration: +d.lengthSeconds || null,
      upload_date: (m.uploadDate || m.publishDate || '').slice(0, 10).replace(/-/g, '') });
    if (r.videoDetails) Object.assign(out, { description: d.shortDescription || '', tags: d.keywords || [],
      category: m.category || null, view_count: +d.viewCount || null, like_count: +m.likeCount || null });
    if (p.status !== 'OK') {
      const why = (p.reason || p.status || '').replace(/[‘’]/g, "'");
      // "Try again later" is YouTube rate-limiting the account. Only wlrun's own
      // words count as final; anything unfamiliar is an error, tried again.
      const status = /not a bot|try again later|playerCaptchaViewModel/i.test(JSON.stringify(p)) ? 'blocked'
        : /\bage\b/i.test(why) ? 'age_restricted'
        : /unavailable|private|removed|terminated/i.test(why) ? 'unavailable' : 'error';
      return { ...out, status, note: why };
    }
    const cap = r.captions?.playerCaptionsTracklistRenderer;
    const tracks = cap?.captionTracks || [];
    if (!tracks.length) return { ...out, status: 'no_captions', note: 'no caption tracks' };
    const track = tracks[cap.audioTracks?.[cap.defaultAudioTrackIndex || 0]?.defaultCaptionTrackIndex ?? 0] || tracks[0];
    out.language = track.languageCode; out.generated = track.kind === 'asr';

    await sleep(rand(2, 4));
    const btn = await until(() => document.querySelector('ytd-video-description-transcript-section-renderer button'), 15);
    if (!btn) return { ...out, status: 'error', note: 'no transcript button' };
    btn.click();
    // The last video's lines can still be in the panel: wait for different text
    // that has stopped growing.
    let last = '', same = 0;
    const segs = await until(() => {
      const s = readPanel(), t = joined(s);
      same = t && t !== before && t === last && inOrder(s) ? same + 1 : 0;
      last = t;
      return same >= 3 ? s : null;
    }, 30);
    if (!segs) return { ...out, status: 'error', note: 'no clean transcript in the panel' };
    if (resp()?.videoDetails?.videoId !== id) return { ...out, status: 'error', note: 'tab moved to another video' };
    return { ...out, ...extras[id], status: 'ok', segments: segs };
  }

  G.run = async ids => {
    if (G.running) return;
    // Not known counts as signed in.
    if (window.ytcfg?.get('LOGGED_IN') !== false) { G.state = 'STOPPED: signed in. Use a signed-out browser'; return; }
    G.running = true; G.stop = false; G.state = 'running';
    let errors = 0;
    try {
      await loaded;
      ids = ids.filter(id => !G.results[id] || ['error', 'blocked'].includes(G.results[id].status));
      for (const [i, id] of ids.entries()) {
        if (G.stop) { G.state = 'stopped by request'; return; }
        const began = performance.now();
        const res = await grab(id);
        G.results[id] = { ...res, grabbed_at: new Date().toISOString() };
        await (await box()).put('/rundown-grab/' + id, new Response(JSON.stringify(G.results[id])));
        G.log.push(id + ' ' + res.status + ' ' + (res.segments?.length || res.note || '') + ' '
          + Math.round((performance.now() - began) / 1000) + 's'
          + (res.status === 'ok' && !res.heatmap ? ' no page data' : ''));
        if (res.status === 'blocked') { G.state = 'STOPPED: bot check'; return; }
        errors = res.status === 'error' ? errors + 1 : 0;
        if (errors >= 2) { G.state = 'STOPPED: two errors in a row'; return; }
        if (i < ids.length - 1) await sleep(rand(...GAP));
      }
      G.state = 'chunk done';
    } catch (e) {
      G.state = 'STOPPED: ' + e.message;
    } finally {
      G.running = false;
    }
  };

  // A link to click, not an automatic download: the browser asks before a page
  // may save several files by itself.
  G.link = name => {
    document.querySelector('#rundown-link')?.remove();
    const a = document.createElement('a');
    a.id = 'rundown-link'; a.download = name; a.textContent = 'Save ' + name;
    a.href = URL.createObjectURL(new Blob([JSON.stringify(Object.values(G.results))], { type: 'application/json' }));
    a.style.cssText = 'position:fixed;top:70px;left:20px;z-index:99999;padding:14px 20px;background:#f0b429;color:#000;font-size:18px';
    document.body.append(a);
    return Object.keys(G.results).length + ' results, ' + Math.round(JSON.stringify(G.results).length / 1024) + ' KB';
  };
  return 'ready';
})();

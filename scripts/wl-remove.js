// Takes videos off YouTube's Watch Later list, through the page's own menu. Paste into
// https://www.youtube.com/playlist?list=WL (signed in), then rundownRemove.run([ids from
// `leaving.py ids`]). `dry` finds each row and its menu entry and clicks nothing that removes.
// When it is done: rundownRemove.removed is for `leaving.py done`. Never .missing: a page that stopped
// loading looks the same as a video that is gone, and mark_left.py settles that from the copied list.
// It never opens a video, so nothing lands in the watch history.
(() => {
  const sleep = s => new Promise(r => setTimeout(r, s * 1000));
  const until = async (fn, secs) => {
    for (let t = 0; t < secs * 4; t++) { const v = fn(); if (v) return v; await sleep(.25); }
    return null;
  };
  const rows = () => [...document.querySelectorAll('ytd-playlist-video-renderer')];
  const idOf = r => r.data?.videoId || (r.querySelector('a#video-title')?.href.match(/[?&]v=([\w-]{11})/) || [])[1];
  const rowFor = id => rows().find(r => idOf(r) === id);
  const G = window.rundownRemove = { state: 'idle', removed: [], missing: [], log: [], stop: false };

  // The list loads 100 at a time as it is scrolled.
  G.load = async () => {
    for (let last = -1, same = 0; same < 4;) {
      const n = rows().length;
      same = n === last ? same + 1 : 0;
      last = n;
      window.scrollTo(0, document.documentElement.scrollHeight);
      await sleep(1.2);
    }
    return rows().length;
  };
  G.list = () => rows().map(idOf).filter(Boolean);

  // The entry has to say, in YouTube's own data, that it takes THIS row off THIS list.
  const removesThis = (item, row) => {
    const edit = item.data?.serviceEndpoint?.playlistEditEndpoint;
    return edit?.playlistId === 'WL' && edit.actions?.length === 1 &&
      edit.actions[0].action === 'ACTION_REMOVE_VIDEO' && !!row.data?.setVideoId && edit.actions[0].setVideoId === row.data.setVideoId;
  };

  G.run = async (ids, dry = false) => {
    if (!/[?&]list=WL(&|$)/.test(location.search)) { G.state = 'STOPPED: not on the Watch Later page'; return; }
    if (G.state === 'running') return;
    G.state = 'running'; G.stop = false;
    let failed = 0;
    try {
      if (ids.some(id => !rowFor(id))) await G.load();
      for (const id of ids) {
        if (G.stop) { G.state = 'stopped by request'; return; }
        const row = rowFor(id);
        if (!row) { G.missing.push(id); G.log.push(id + ' not on the list'); continue; }
        row.scrollIntoView({ block: 'center' });
        await sleep(.5);
        row.querySelector('ytd-menu-renderer button')?.click();
        const item = await until(() => [...document.querySelectorAll('ytd-menu-popup-renderer ytd-menu-service-item-renderer')]
          .find(i => i.offsetParent && removesThis(i, row)), 5);
        if (item && !dry) (item.querySelector('tp-yt-paper-item') || item).click();
        const ok = item && (dry || await until(() => !rowFor(id), 10));
        if (dry || !item) document.body.click();
        G.log.push(id + (ok ? dry ? ' would be removed' : ' removed' : item ? ' still there' : ' no such menu entry'));
        if (ok && !dry) G.removed.push(id);
        failed = ok ? 0 : failed + 1;
        if (failed >= 2) { G.state = 'STOPPED: two in a row failed'; return; }
        await sleep(1.5 + Math.random() * 2);
      }
      G.state = 'done';
    } catch (e) {
      G.state = 'STOPPED: ' + e.message;
    }
  };
  return 'ready, ' + rows().length + ' rows loaded';
})();

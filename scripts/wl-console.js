// Watch Later -> clipboard (zero-setup path, same spirit as the original
// transcript snippet).
//
// 1. Open https://www.youtube.com/playlist?list=WL
// 2. Scroll to the bottom repeatedly until all videos are loaded
//    (WL lazy-loads ~100 at a time; End key works)
// 3. Paste this whole file into the DevTools console
// 4. On the PC: gleaner batch --clip
var ids = [...new Set(
  [...document.querySelectorAll('a#video-title, ytd-playlist-video-renderer a#video-title-link')]
    .map(a => (a.href.match(/[?&]v=([A-Za-z0-9_-]{11})/) || [])[1])
    .filter(Boolean)
)];
var urls = ids.map(id => 'https://youtu.be/' + id).join('\n');
console.log(ids.length + ' videos collected');
copy(urls);

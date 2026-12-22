// 流量統計（Cloudflare Web Analytics）。站長自己的裝置開一次 /?me=1 就不再計入，/?me=0 恢復。
// 識別碼由 build_articles.py 寫在 data-token；只在正式網站統計，本機測試不算。
(() => {
  const token = document.currentScript.dataset.token;
  const KEY = 'skip-stats';
  const me = new URLSearchParams(location.search).get('me');
  let skip = false, saved = true;
  try {
    if (me === '1') localStorage.setItem(KEY, '1');
    if (me === '0') localStorage.removeItem(KEY);
    skip = localStorage.getItem(KEY) === '1';
  } catch { saved = false; }

  if (me === '1' || me === '0') {
    const note = document.createElement('div');
    note.setAttribute('role', 'status');
    note.textContent = !saved ? '這個瀏覽器無法儲存設定，瀏覽仍會計入統計'
      : skip ? '✓ 設定完成：這個瀏覽器不會計入流量統計' : '已恢復：這個瀏覽器會計入流量統計';
    note.style.cssText = 'position:fixed;left:16px;right:16px;bottom:24px;z-index:9999;margin:auto;max-width:460px;'
      + 'padding:16px 20px;border-radius:14px;background:#1f2a44;color:#fff;font-size:17px;line-height:1.5;text-align:center;'
      + 'box-shadow:0 8px 28px rgba(0,0,0,.25)';
    document.body.append(note);
    setTimeout(() => note.remove(), 10000);
  }

  if (skip || me === '1' || location.hostname !== 'usstock24.net') return;
  const beacon = document.createElement('script');
  beacon.type = 'module';
  beacon.src = 'https://static.cloudflareinsights.com/beacon.min.js';
  beacon.dataset.cfBeacon = JSON.stringify({ token });
  document.body.append(beacon);
})();

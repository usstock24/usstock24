'use strict';
{
const query = (selector) => document.querySelector(selector);
const format = new Intl.NumberFormat('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const time = new Intl.DateTimeFormat('zh-TW', {timeZone:'Asia/Taipei', hour:'2-digit', minute:'2-digit', second:'2-digit', hourCycle:'h23'});
let selected = 0;
const axisWidth = 58;
// 紅漲綠跌（台灣習慣）：2026/12/22 晚上起由 build_articles.py 在 <html> 加上 red-up；網址加 ?colors=new 可先預覽
const root = document.documentElement;
if (new URLSearchParams(location.search).get('colors') === 'new') root.classList.add('red-up');
const redUp = root.classList.contains('red-up');
const pct = (change) => redUp ? (change > 0 ? '▲ ' : change < 0 ? '▼ ' : '') + Math.abs(change).toFixed(2) + '%'
  : (change >= 0 ? '+' : '') + change.toFixed(2) + '%';
const tone = (change) => redUp && !change ? '' : change >= 0 ? 'up' : 'down';
function currentQuote(index) {
  const history = indexHistory[index];
  const close = history.at(-1)[4];
  const previousClose = history.at(-2)[4];
  return {close,change:(close/previousClose-1)*100};
}
function candles(index, count) {
  return indexHistory[index].slice(-count).map(([date,open,high,low,close]) => ({
    date,open,high,low,close
  }));
}
function drawCandles(canvas, values, ticks) {
  const {width,height} = canvas.getBoundingClientRect();
  if (!width || !height) return;
  const scale = window.devicePixelRatio || 1;
  canvas.width = Math.round(width*scale);
  canvas.height = Math.round(height*scale);
  const context = canvas.getContext('2d');
  context.scale(scale,scale);
  const right = width-(ticks ? axisWidth : 1);
  const top = ticks ? 12 : 2;
  const bottom = height-(ticks ? 12 : 2);
  const low = Math.min(...values.map(value => value.low));
  const high = Math.max(...values.map(value => value.high));
  const gap = (high-low)*.08;
  const upper = high+gap;
  const lower = low-gap;
  const y = value => top+(upper-value)/(upper-lower)*(bottom-top);
  if (ticks) {
    context.font = '12px system-ui';
    const css = getComputedStyle(document.documentElement), color = name => css.getPropertyValue(name).trim();
    context.fillStyle = color('--muted');
    context.strokeStyle = color('--line');
    for (let i=0;i<5;i++) {
      const level = upper-(upper-lower)*i/4;
      const row = y(level);
      context.beginPath();
      context.moveTo(0,row);
      context.lineTo(right,row);
      context.stroke();
      context.fillText(Math.round(level).toLocaleString('en-US'),right+7,row+4);
    }
  }
  const slot = right/values.length;
  const bodyWidth = Math.max(1,Math.min(slot*.57,ticks ? 17 : 4));
  values.forEach(({open,high,low,close},i) => {
    const x = (i+.5)*slot;
    context.strokeStyle = context.fillStyle = close>=open ? getComputedStyle(document.documentElement).getPropertyValue('--up').trim() : getComputedStyle(document.documentElement).getPropertyValue('--down').trim();
    context.beginPath();
    context.moveTo(x,y(high));
    context.lineTo(x,y(low));
    context.stroke();
    context.fillRect(x-bodyWidth/2,Math.min(y(open),y(close)),bodyWidth,Math.max(1,Math.abs(y(open)-y(close))));
  });
}
function updateCardValues() {
  document.querySelectorAll('.index').forEach((card,i) => {
    const {close,change} = currentQuote(i);
    card.querySelector('strong').textContent = format.format(close);
    const small = card.querySelector('small');
    small.className = tone(change);
    small.textContent = pct(change);
  });
}
indices.forEach(([name],i) => {
  const card = document.createElement('button');
  card.className = 'index';
  card.innerHTML = '<span class="index-title">'+name+'</span><strong></strong><small></small><canvas class="spark" aria-hidden="true"></canvas>';
  card.addEventListener('click',() => { selected = i; renderCards(); renderTradingView(); query('.chart-panel').scrollIntoView({block:'start'}); });
  query('#indices').append(card);
});
updateCardValues();
function renderCards() {
  query('#chart-title').textContent = indices[selected][0];
  document.querySelectorAll('.index').forEach((card,i) => {
    card.classList.toggle('active',i === selected);
    card.setAttribute('aria-pressed',String(i === selected));
    drawCandles(card.querySelector('canvas'),candles(i,12),false);
  });
}
query('#cards-date').textContent = snapshot.date.replaceAll('-','/')+' 收盤';
let tradingViewInterval = '15';
let requestedWidget = '';
let widgetTimer;
let tradingViewComponent;
function loadTradingViewComponent() {
  if (customElements.get('tv-advanced-chart')) return Promise.resolve();
  if (tradingViewComponent) return tradingViewComponent;
  tradingViewComponent = new Promise((resolve,reject) => {
    const module = document.createElement('script');
    module.type = 'module';
    module.src = 'https://widgets.tradingview-widget.com/w/zh_TW/tv-advanced-chart.js';
    module.onload = () => customElements.get('tv-advanced-chart') ? resolve() : reject();
    module.onerror = reject;
    document.head.append(module);
  }).catch(error => { tradingViewComponent = null; throw error; });
  return tradingViewComponent;
}
function renderTradingView(force = false) {
  const [name,,,symbol,symbolPath,proxy] = indices[selected];
  query('#tradingview-proxy').textContent = '圖表代號：'+proxy+' · 台灣時間';
  const widgetId = symbol+'/'+tradingViewInterval;
  if (!force && widgetId === requestedWidget) return;
  requestedWidget = widgetId;
  clearTimeout(widgetTimer);
  const status = query('#tradingview-status');
  const retry = query('#tradingview-retry');
  const host = query('#tradingview-chart');
  query('#tradingview-direct').href = 'https://www.tradingview.com/symbols/'+symbolPath+'/';
  status.textContent = '正在載入 TradingView 圖表…';
  status.hidden = false;
  retry.hidden = true;
  host.hidden = true;
  const container = document.createElement('div');
  host.replaceChildren(container);
  const current = () => host.contains(container);
  const fail = () => {
    if (!current()) return;
    clearTimeout(widgetTimer);
    host.hidden = true;
    status.textContent = 'TradingView 圖表無法在此環境載入（例如 Claude artifact 會封鎖外部腳本）。請點下方連結到 TradingView 查看，或在本機／一般網站主機開啟本站。';
    status.hidden = false;
    retry.hidden = false;
  };
  const tryLegacy = () => {
    if (!current()) return;
    clearTimeout(widgetTimer);
    container.className = 'tradingview-widget-container';
    const widget = document.createElement('div');
    widget.className = 'tradingview-widget-container__widget';
    const credit = document.createElement('div');
    credit.className = 'tradingview-widget-copyright';
    const link = document.createElement('a');
    link.href = query('#tradingview-direct').href;
    link.target = '_blank';
    link.rel = 'noopener nofollow';
    link.textContent = name+' 圖表 · TradingView';
    credit.append(link);
    const script = document.createElement('script');
    script.src = 'https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js';
    script.async = true;
    script.textContent = JSON.stringify({
      symbol,interval:tradingViewInterval,timezone:'Asia/Taipei',locale:'zh_TW',
      theme:'light',style:'1',autosize:true,hide_volume:true,
      allow_symbol_change:false,hide_top_toolbar:false,hide_side_toolbar:true
    });
    script.onload = () => {
      if (!current()) return;
      if (!container.querySelector('iframe')) return;
      clearTimeout(widgetTimer);
      host.hidden = false;
      status.hidden = true;
    };
    script.onerror = fail;
    widgetTimer = setTimeout(fail,6500);
    container.replaceChildren(widget,credit,script);
  };
  widgetTimer = setTimeout(tryLegacy,5500);
  loadTradingViewComponent().then(() => {
    if (!current() || container.className) return;
    clearTimeout(widgetTimer);
    const widget = document.createElement('tv-advanced-chart');
    widget.setAttribute('symbol',symbol);
    widget.setAttribute('interval',tradingViewInterval);
    widget.setAttribute('timezone','Asia/Taipei');
    widget.setAttribute('locale','zh_TW');
    widget.setAttribute('aria-label',name+' TradingView K 線圖');
    container.className = 'tradingview-modern';
    host.hidden = false;
    container.append(widget);
    status.hidden = true;
  },() => { if (current() && !container.className) tryLegacy(); });
}
query('#tradingview-retry').onclick = () => renderTradingView(true);
const intervalButtons = document.querySelectorAll('[data-tradingview-interval]');
intervalButtons.forEach(button => button.onclick = () => {
  tradingViewInterval = button.dataset.tradingviewInterval;
  intervalButtons.forEach(item => {
    const active = item === button;
    item.classList.toggle('active',active);
    item.setAttribute('aria-pressed',String(active));
  });
  renderTradingView();
});
const cardsObserver = new ResizeObserver(renderCards);
cardsObserver.observe(query('#indices'));
renderCards();
renderTradingView();
const updateClock = () => { query('#clock').textContent = time.format(new Date()); };
updateClock();
setInterval(updateClock,1000);
let sort = {column:4,direction:-1};
function renderStocks() {
  const search = query('#stock-search').value.trim().toLowerCase();
  const rows = stocks.map((stock,index) => [...stock,index+1]).filter(([symbol,name]) => (symbol+' '+name).toLowerCase().includes(search));
  if (sort.column) rows.sort((a,b) => (a[sort.column]-b[sort.column])*sort.direction);
  query('#stock-rows').innerHTML = rows.map(([symbol,name,price,change,cap,dailyChange,rank]) => '<tr><td class="stock-rank">'+rank+'</td><td class="stock-name"><b>'+symbol+'</b><small>'+name+'</small></td><td>'+format.format(price)+'</td><td class="'+tone(dailyChange)+'">'+pct(dailyChange)+'</td><td class="'+tone(change)+'">'+pct(change)+'</td><td>'+format.format(cap*10)+'</td></tr>').join('') || '<tr><td colspan="6">查無符合的個股</td></tr>';
}
query('#stock-search').oninput = renderStocks;
document.querySelectorAll('[data-sort]').forEach(button => button.onclick = () => {
  const column = {price:2,change:3,cap:4,daily:5}[button.dataset.sort];
  sort = {column,direction:sort.column === column ? -sort.direction : -1};
  document.querySelectorAll('th[aria-sort]').forEach(th => th.removeAttribute('aria-sort'));
  button.closest('th').setAttribute('aria-sort',sort.direction < 0 ? 'descending' : 'ascending');
  renderStocks();
});
renderStocks();
// 指數卡片與個股表由 data/market.json 更新（每小時排程執行 scripts/update_market.py）；讀不到時保留 js/data.js 的快照。
function loadMarket() {
  return fetch('data/market.json',{cache:'no-store'})
    .then(response => response.ok ? response.json() : Promise.reject(new Error(response.status)))
    .then(data => {
      if (data.updatedAt === snapshot.updatedAt) return;
      snapshot.updatedAt = data.updatedAt;
      snapshot.date = data.date;
      snapshot.label = data.label;
      data.indexHistory.forEach((history,i) => { if (history.length > 1) indexHistory[i] = history; });
      stocks.splice(0,stocks.length,...data.stocks);
      query('#data-mode').textContent = data.session === '盤中' ? '延遲行情' : '最新收盤';
      query('#snapshot-label').textContent = data.label;
      query('#cards-date').textContent = data.label;
      query('#cards-source').innerHTML = '<a href="https://finance.yahoo.com/">Yahoo Finance</a>（約延遲 15 分鐘）';
      query('#footer-mode').textContent = '行情每小時更新、約延遲 15 分鐘';
      query('#stock-source').textContent = data.label+' · 價格與漲跌來自 Yahoo Finance（約延遲 15 分鐘）· 市值以最新價乘流通股數估算'+(data.missing?.length ? ' · 暫無資料：'+data.missing.join('、') : '');
      updateCardValues();
      renderCards();
      renderStocks();
    })
    .catch(() => {}); // 讀不到就維持目前畫面
}
loadMarket();
const reportSelect = query('#report-hour');
const hourFormat = new Intl.DateTimeFormat('zh-TW', {
  timeZone:'Asia/Taipei', month:'2-digit', day:'2-digit',
  hour:'2-digit', minute:'2-digit', hourCycle:'h23'
});
// 每日三報由 data/reports.json 提供。
// 每則有 slot（公開時間，台灣時間）與 published（來源發布時間，UTC）；發布時間晚於公開時間的會被略過。
let reports = [];
let reportTimes = [];
const publishedLabel = report => (report.approx ? '約 ' : '')+hourFormat.format(new Date(report.published));
function showReport(index) {
  reportSelect.value = String(index);
  const report = reports[index];
  const timeLabel = hourFormat.format(reportTimes[index]);
  query('#report-time').textContent = timeLabel;
  query('#report-headline').textContent = report.title;
  query('#report-market').textContent = report.market;
  query('#report-context').textContent = report.news;
  const source = query('#report-source');
  source.href = report.url;
  source.textContent = report.source+' · '+publishedLabel(report);
  const tone = query('#report-tone');
  tone.textContent = '市場氣氛：'+report.tone;
  tone.dataset.tone = report.tone;
  query('#report-watch').textContent = report.watch;
  query('#report-conclusion').textContent = report.conclusion || '';
  query('#report-conclusion-row').hidden = !report.conclusion;
  query('#report-duration').textContent = durationLabel(report);
  query('#play-report').setAttribute('aria-label','播放 '+timeLabel+' 短影音');
  query('#short-time').textContent = ' · '+timeLabel;
  query('#short-count').textContent = (index+1)+'/'+reports.length;
  query('#older-report').disabled = index === reports.length-1;
  query('#newer-report').disabled = index === 0;
  // YouTube 連結：已上傳且到了公開時間才顯示「在 YouTube 觀看」
  const yt = report.youtube, watch = query('#yt-watch');
  const live = yt && yt.url && (!yt.publishAt || Date.parse(yt.publishAt) <= Date.now());
  watch.hidden = !live;
  if (live) watch.href = yt.url;
  loadShort(report);
  showPreviousReports(index);
}
reportSelect.onchange = () => showReport(Number(reportSelect.value));
// 排程會提前寫好下一則快報；網頁只顯示公開時間已到的快報，並自動切換。
let reportData = null;
function renderReports() {
  const now = Date.now();
  const previousSlot = reports.length && Number(reportSelect.value) > 0 ? reports[Number(reportSelect.value)].slot : null;
  const visible = reportData.reports
    .filter(report => Date.parse(report.slot) <= now && Date.parse(report.slot) > now-7*86400000 && Date.parse(report.published) <= Date.parse(report.slot))
    .sort((a,b) => Date.parse(b.slot)-Date.parse(a.slot))
    .slice(0,24);
  if (!visible.length) throw new Error('empty');
  if (JSON.stringify(visible) === JSON.stringify(reports)) return; // 內容沒變（含新加上的影片）就不重畫
  reports = visible;
  reportTimes = reports.map(report => new Date(report.slot));
  reportSelect.replaceChildren(...reportTimes.map((date,index) => new Option(hourFormat.format(date),String(index))));
  for (const id of ['#play-report','#older-report','#newer-report','#report-hour']) query(id).disabled = false;
  query('#report-updated').textContent = '最新快報 '+hourFormat.format(reportTimes[0])+' · ';
  const keep = previousSlot ? reports.findIndex(report => report.slot === previousSlot) : -1;
  showReport(keep > 0 ? keep : 0);
}
function loadReports() {
  return fetch('data/reports.json',{cache:'no-store'})
    .then(response => response.ok ? response.json() : Promise.reject(new Error(response.status)))
    .then(data => { reportData = data; renderReports(); })
    .catch(() => {
      if (reports.length) return; // 已有畫面時，暫時讀不到就保留舊資料，下次再試
      query('#report-headline').textContent = '快報資料暫時無法載入，請稍後重新整理。';
      for (const id of ['#play-report','#older-report','#newer-report','#report-hour']) query(id).disabled = true;
      query('#previous-reports').hidden = true;
    });
}
function scheduleTopOfHour() {
  const next = new Date();
  next.setMinutes(60,2,0); // 下一個整點過 2 秒
  setTimeout(() => { loadReports(); loadMarket(); scheduleTopOfHour(); },next - Date.now());
}
scheduleTopOfHour();
setInterval(() => { loadReports(); loadMarket(); },5*60*1000);
document.addEventListener('visibilitychange',() => { if (!document.hidden) { loadReports(); loadMarket(); } });
query('#older-report').onclick = () => showReport(Math.min(reports.length-1,Number(reportSelect.value)+1));
query('#newer-report').onclick = () => showReport(Math.max(0,Number(reportSelect.value)-1));
const dialog = query('#video-dialog');
let elapsed = 0;
let timer;
let scene = -1;
let slides = [];
function showSlide() {
  query('#progress').value = elapsed;
  const index = elapsed < 6 ? 0 : elapsed < 18 ? 1 : elapsed < 31 ? 2 : 3;
  if (scene === index) return;
  scene = index;
  const [heading,caption,speech] = slides[index];
  query('#slide').replaceChildren(Object.assign(document.createElement('strong'),{textContent:heading}),Object.assign(document.createElement('p'),{textContent:caption}));
  if ('speechSynthesis' in window) {
    window.speechSynthesis.cancel();
    const voice = new SpeechSynthesisUtterance(speech || caption);
    voice.lang = 'zh-TW';
    window.speechSynthesis.speak(voice);
  }
}
function startPlayback() {
  query('#toggle-video').textContent = '暫停';
  timer = setInterval(() => {
    elapsed++;
    showSlide();
    if (elapsed === 45) { clearInterval(timer); timer = null; window.speechSynthesis?.cancel(); query('#toggle-video').textContent = '重播'; }
  },1000);
}
function durationLabel(report) {
  const seconds = Math.round(report.videoSeconds || 45);
  return Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0');
}
const video = query('#report-video');
function setVideoMode(on) {
  video.hidden = !on;
  for (const id of ['#slide','#progress','#toggle-video']) query(id).hidden = on;
}
function playReport(index) {
  const report = reports[index];
  query('#video-title').textContent = hourFormat.format(reportTimes[index])+' 美股快報';
  if (report.video && !brokenVideos.has(report.video)) {
    // 有排程做好的短影音就播放影片。
    setVideoMode(true);
    video.src = report.video;
    dialog.showModal();
    video.play().catch(() => {}); // 瀏覽器擋自動播放時，使用者按播放鍵即可
    return;
  }
  setVideoMode(false);
  const {title,market,news,tone,watch,narration={}} = report;
  // 有旁白稿時朗讀旁白（較口語），畫面仍顯示快報文字。
  // 開場一律念出標題，與短影音相同。
  const intro = '台灣時間 '+new Date(report.slot).toLocaleString('zh-TW',{timeZone:'Asia/Taipei',hour:'numeric',hourCycle:'h23'}).replace(/\D/g,'')+' 點，美股快報。'+title+'。';
  slides = [[title,hourFormat.format(reportTimes[index])+' 台灣時間 · 美股快報',intro],
    ['盤勢追蹤',market,narration.market],['市場新聞',news,narration.news],['觀察重點 · 市場氣氛'+tone,watch,narration.watch]];
  elapsed = 0; scene = -1; dialog.showModal(); showSlide(); startPlayback();
}
// Shorts 播放器：直接在頁面上播放直式短影音；沒有影片的快報才用彈出視窗的簡易版。
const shortPlayer = query('#short-player');
const inlineVideo = query('#inline-video');
let shortPlaying = false;
const brokenVideos = new Set(); // 讀不到的影片（例如還沒部署到網站），改用文字版播放
inlineVideo.addEventListener('error',() => {
  const src = inlineVideo.getAttribute('src');
  if (!src) return;
  brokenVideos.add(src);
  stopShort();
  shortPlayer.classList.add('no-video');
});
const COVER_TIME = 2.2; // 停在開場標題畫面當封面（同 YouTube 封面、scripts/short_covers.py）
const coverOf = video => video.replace(/\.mp4$/,'.jpg'); // 每支影片旁邊的封面圖
inlineVideo.addEventListener('loadedmetadata',() => { if (!shortPlayer.classList.contains('playing')) inlineVideo.currentTime = COVER_TIME; });
function stopShort() {
  shortPlayer.classList.remove('playing');
  inlineVideo.controls = false;
}
function loadShort(report) {
  const resume = shortPlaying;
  inlineVideo.pause();
  stopShort();
  if (report.video && !brokenVideos.has(report.video)) {
    if (inlineVideo.getAttribute('src') !== report.video) { inlineVideo.poster = coverOf(report.video); inlineVideo.src = report.video; }
    else if (!resume) inlineVideo.currentTime = COVER_TIME;
    shortPlayer.classList.remove('no-video');
    if (resume) playShort();
  } else {
    inlineVideo.removeAttribute('src');
    inlineVideo.removeAttribute('poster');
    inlineVideo.load();
    shortPlayer.classList.add('no-video');
  }
}
function playShort() {
  const index = Number(reportSelect.value);
  if (!reports[index].video || brokenVideos.has(reports[index].video)) { playReport(index); return; }
  shortPlayer.classList.add('playing');
  inlineVideo.controls = true;
  inlineVideo.currentTime = 0;
  inlineVideo.play().catch(() => stopShort());
}
query('#play-report').onclick = playShort;
inlineVideo.onplay = () => { shortPlaying = true; };
inlineVideo.onpause = () => { if (!inlineVideo.seeking) shortPlaying = false; };
inlineVideo.onended = () => { shortPlaying = false; stopShort(); inlineVideo.currentTime = COVER_TIME; };
shortPlayer.addEventListener('keydown',event => {
  if (event.key === 'ArrowDown') { event.preventDefault(); query('#older-report').click(); }
  if (event.key === 'ArrowUp') { event.preventDefault(); query('#newer-report').click(); }
});
query('#close-video').onclick = () => dialog.close();
dialog.onclose = () => { clearInterval(timer); timer = null; window.speechSynthesis?.cancel(); video.pause(); video.removeAttribute('src'); video.load(); };
query('#toggle-video').onclick = () => {
  if (timer) { clearInterval(timer); timer = null; query('#toggle-video').textContent = '繼續'; window.speechSynthesis?.pause(); return; }
  if (elapsed === 45) { elapsed = 0; scene = -1; showSlide(); } else { window.speechSynthesis?.resume(); }
  startPlayback();
};

// 封面影片進入畫面附近才載入，避免一次下載 23 支影片的資料。
const coverObserver = 'IntersectionObserver' in window ? new IntersectionObserver(entries => {
  for (const entry of entries) {
    if (!entry.isIntersecting) continue;
    const cover = entry.target;
    cover.src = cover.dataset.src;
    coverObserver.unobserve(cover);
  }
},{root:query('#recent-reports'),rootMargin:'0px 400px'}) : null;
const shelf = query('#recent-reports');
function updateShelfArrows() {
  query('#shelf-left').disabled = shelf.scrollLeft <= 2;
  query('#shelf-right').disabled = shelf.scrollLeft+shelf.clientWidth >= shelf.scrollWidth-2;
}
shelf.addEventListener('scroll',updateShelfArrows,{passive:true});
addEventListener('resize',updateShelfArrows);
query('#shelf-left').onclick = () => shelf.scrollBy({left:-shelf.clientWidth*0.8,behavior:'smooth'});
query('#shelf-right').onclick = () => shelf.scrollBy({left:shelf.clientWidth*0.8,behavior:'smooth'});
function showPreviousReports(selectedIndex) {
  // 前幾則快報的 Shorts（左右捲動）：封面和上方播放器一樣，停在影片開場的標題畫面；點了就在上方播放。
  const previous = reports.slice(selectedIndex+1,selectedIndex+24);
  query('#previous-reports').hidden = previous.length === 0;
  query('#previous-label').textContent = '前 '+previous.length+' 則快報';
  shelf.replaceChildren(...previous.map((report,offset) => {
    const index = selectedIndex+1+offset;
    const label = hourFormat.format(reportTimes[index]);
    const card = document.createElement('button');
    card.type = 'button';
    card.className = 'short-card';
    card.innerHTML = '<span class="play-icon" aria-hidden="true">▶</span><span class="short-card-duration"></span>';
    const fallback = () => {
      const text = document.createElement('span');
      text.className = 'short-card-fallback';
      text.textContent = label+' '+report.title;
      return text;
    };
    const videoCover = () => {
      const cover = document.createElement('video');
      cover.className = 'short-video';
      cover.muted = true;
      cover.playsInline = true;
      cover.preload = 'metadata';
      cover.tabIndex = -1;
      cover.addEventListener('loadedmetadata',() => { cover.currentTime = COVER_TIME; });
      cover.addEventListener('error',() => { brokenVideos.add(report.video); cover.replaceWith(fallback()); });
      cover.dataset.src = report.video;
      if (coverObserver) coverObserver.observe(cover); else cover.src = report.video;
      return cover;
    };
    if (report.video && !brokenVideos.has(report.video)) {
      const image = document.createElement('img');
      image.className = 'short-video';
      image.alt = '';
      image.loading = 'lazy';
      image.decoding = 'async';
      image.addEventListener('error',() => image.replaceWith(videoCover()), {once: true});
      image.src = coverOf(report.video);
      card.prepend(image);
    } else {
      card.prepend(fallback());
    }
    card.querySelector('.short-card-duration').textContent = durationLabel(report);
    card.setAttribute('aria-label','播放 '+label+' '+report.title);
    card.onclick = () => {
      showReport(index);
      playShort();
      const box = query('.report-feature').getBoundingClientRect();
      if (box.top < 0 || box.top > innerHeight*0.6) query('.report-feature').scrollIntoView({behavior:'smooth',block:'start'});
    };
    return card;
  }));
  shelf.scrollLeft = 0;
  updateShelfArrows();
}

// TradingView 即時（延遲）小工具：在 Claude artifact 等禁止外部腳本的環境會自動退回靜態資料。
function embedTradingViewWidget(host, file, config, onReady, onFail) {
  const box = document.createElement('div');
  box.className = 'tradingview-widget-container';
  const inner = document.createElement('div');
  inner.className = 'tradingview-widget-container__widget';
  const script = document.createElement('script');
  script.src = 'https://s3.tradingview.com/external-embedding/'+file;
  script.async = true;
  script.textContent = JSON.stringify(config);
  let done = false;
  const finish = ok => { if (done) return; done = true; clearInterval(poll); clearTimeout(limit); ok ? onReady() : onFail(); };
  const poll = setInterval(() => { if (box.querySelector('iframe')) finish(true); },400);
  const limit = setTimeout(() => finish(Boolean(box.querySelector('iframe'))),8000);
  script.onerror = () => finish(false);
  box.append(inner,script);
  host.replaceChildren(box);
}
let liveStocksRequested = false;
function setStockView(view) {
  const live = view === 'live';
  query('#stock-snapshot').hidden = live;
  query('#stock-live').hidden = !live;
  query('#stock-search').hidden = live;
  for (const [selector,active] of [['#show-snapshot',!live],['#show-live',live]]) {
    query(selector).classList.toggle('active',active);
    query(selector).setAttribute('aria-pressed',String(active));
  }
  if (!live || liveStocksRequested) return;
  liveStocksRequested = true;
  const host = query('#stock-live-widget');
  const status = query('#stock-live-status');
  status.textContent = '正在載入 TradingView 即時報價…';
  embedTradingViewWidget(host,'embed-widget-market-quotes.js',{
    width:'100%',height:'100%',colorTheme:'light',isTransparent:false,showSymbolLogo:true,locale:'zh_TW',
    symbolsGroups:[{name:'市值前 20 大',symbols:stocks.map(([symbol,name]) => ({name:(liveSymbols[symbol]||symbol),displayName:symbol+' '+name}))}]
  },() => { status.hidden = true; },() => {
    host.replaceChildren();
    status.textContent = '這個環境無法載入 TradingView 即時報價（例如 Claude artifact 會封鎖外部腳本）。請改看快照表格，或在本機／一般網站主機開啟本站。';
    liveStocksRequested = false;
  });
}
query('#show-snapshot').onclick = () => setStockView('snapshot');
query('#show-live').onclick = () => setStockView('live');
query('#snapshot-label').textContent = snapshot.label;
loadReports();
}

// ── 每日美股收盤總整理（橫式長影片，YouTube）：只顯示已到公開時間的影片，按下播放才載入 YouTube ──
{
const query = (selector) => document.querySelector(selector);
let dailyKey = '';
function renderDaily(data) {
  const now = Date.now();
  const videos = (data.videos || []).filter(v => v.youtube && Date.parse(v.publishAt) <= now);
  const section = query('#daily');
  if (!videos.length) { section.hidden = true; return; }
  const latest = videos[0];
  if (dailyKey === latest.youtube.id) return;
  dailyKey = latest.youtube.id;
  section.hidden = false;
  const id = latest.youtube.id;
  const player = query('#daily-player');
  const watch = query('#daily-watch');
  watch.href = latest.youtube.url || 'https://youtu.be/'+id;
  watch.hidden = false;
  const play = (start = 0) => {
    player.innerHTML = '<iframe src="https://www.youtube-nocookie.com/embed/'+id+'?autoplay=1&rel=0&start='+start+'" title="'+(latest.series || '美股收盤總整理')+'" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen></iframe>';
  };
  player.innerHTML = '<button type="button" class="daily-cover" aria-label="播放今天的長影片"><img alt="" src="https://i.ytimg.com/vi/'+id+'/maxresdefault.jpg" data-fb="https://i.ytimg.com/vi/'+id+'/hqdefault.jpg" onload="if(this.naturalWidth<=120&&this.dataset.fb){this.src=this.dataset.fb;delete this.dataset.fb}" onerror="if(this.naturalWidth<=120&&this.dataset.fb){this.src=this.dataset.fb;delete this.dataset.fb}"><span class="play-icon" aria-hidden="true">▶</span></button>';
  player.querySelector('.daily-cover').onclick = () => play();
  const day = new Date(latest.date+'T12:00:00+08:00');
  query('#daily-date').textContent = day.toLocaleDateString('zh-TW',{timeZone:'Asia/Taipei',year:'numeric',month:'long',day:'numeric',weekday:'long'})+' · 約 '+Math.round(latest.seconds/60)+' 分鐘';
  query('#daily-headline').textContent = latest.title;
  query('#daily-title').textContent = latest.series || '美股收盤總整理';
  query('#daily-summary').textContent = latest.summary.replace(/^早安，?(這裡是)?美股觀測站。/,'').replace(/^今天是[^，。]{0,16}[，。]/,'').replace(/^(這是|歡迎收看)[^，。]{0,8}美股一週回顧[，。]/,'');
  const read = query('#daily-article');
  read.hidden = !section.dataset.articles.split(',').includes(latest.date);
  read.href = '/daily/'+latest.date+'/';
  // 這支影片的文章已經有「閱讀文字版」，下面的清單就不重複列
  const listed = [...document.querySelectorAll('.articles li')];
  listed.forEach(item => { item.hidden = item.querySelector('a').getAttribute('href') === read.getAttribute('href'); });
  const list2 = query('.article-list');
  if (list2) list2.hidden = listed.every(item => item.hidden);
  const list = query('#daily-chapters');
  list.innerHTML = '';
  for (const [seconds, name] of latest.chapters || []) {
    const item = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0')+'　'+name;
    button.onclick = () => play(seconds);
    item.append(button);
    list.append(item);
  }
  const more = query('#daily-more');
  more.innerHTML = '';
  if (videos.length > 1) {
    more.append('前幾天：');
    for (const v of videos.slice(1, 6)) {
      const link = document.createElement('a');
      link.href = v.youtube.url; link.target = '_blank'; link.rel = 'noopener';
      link.textContent = v.date.slice(5).replace('-','/')+' '+(v.series && v.series !== '美股收盤總整理' ? '【'+v.series.replace('美股','')+'】' : '')+v.title;
      more.append(link);
    }
  }
}
function loadDaily() {
  fetch('data/longform.json?t='+Date.now()).then(r => r.ok ? r.json() : {videos: []}).then(renderDaily).catch(() => { if (!dailyKey) query('#daily').hidden = true; });
}
query('#daily-details').open = innerWidth >= 1000;
loadDaily();
// 快報停更時說明原因：週六 09:00 到週一 08:00（台灣時間），以及美國假日（日期在部署時填入）
function renderNotice() {
  const at = zone => Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:zone,weekday:'short',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date()).map(part => [part.type,part.value]));
  const here = at('Asia/Taipei'), us = at('America/New_York');
  const hour = Number(here.hour), holiday = us.year+'-'+us.month+'-'+us.day;
  const notice = query('#market-notice');
  const weekend = here.weekday === 'Sun' || (here.weekday === 'Sat' && hour >= 9) || (here.weekday === 'Mon' && hour < 8);
  const closed = notice.dataset.holidays.split(',').includes(holiday);
  notice.hidden = !weekend && !closed;
  if (weekend) notice.textContent = here.weekday === 'Sat' || (here.weekday === 'Sun' && hour < 8)
    ? '美股週末休市，週日早上 8:00 有「下週重點」，每日快報週一早上 8:00 恢復更新。'
    : '美股週末休市，每日快報週一早上 8:00 恢復更新。';
  else if (closed) notice.textContent = '美股 '+Number(us.month)+'/'+Number(us.day)+' 休市（美國假日），行情停在上一個交易日。';
}
renderNotice();
setInterval(renderNotice,60*1000);
setInterval(loadDaily, 5*60*1000);
}

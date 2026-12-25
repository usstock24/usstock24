import React from 'react';
import {AbsoluteFill} from 'remotion';

// 頻道與網站的品牌圖：大頭貼 800×800、橫幅 2560×1440、網站圖示 192×192、分享圖 1200×630。
// 配色與網站「蜜桃清新」相同（2026/12 起，配合 Lucy 的聲音）。
const C = {
  bg: '#f6fbff', sky: '#e3f2ff', line: '#dceaf5', ink: '#23384a', muted: '#5f7689',
  peach: '#ff8a5c', apricot: '#ffc178', deep: '#cf5a2c', up: '#0f8a63', down: '#d63a58',
};
const FONT = '"PingFang TC", "Heiti TC", "Microsoft JhengHei", "Noto Sans CJK TC", "Noto Sans TC", system-ui, sans-serif';
const BG = `radial-gradient(ellipse at 82% 0%, #dcefff 0%, transparent 58%), radial-gradient(ellipse at 8% 100%, #ffe9dc 0%, transparent 55%), ${C.bg}`;

// 標誌：蜜桃漸層圓形，白色圓角上升箭頭，右上一顆小星光。
export const Logo: React.FC<{size: number; shadow?: boolean}> = ({size, shadow = true}) => (
  <svg width={size} height={size} viewBox="0 0 100 100" style={{display: 'block', overflow: 'visible',
    filter: shadow ? `drop-shadow(0 ${size * 0.05}px ${size * 0.09}px rgba(255,138,92,0.35))` : undefined}}>
    <defs>
      <linearGradient id="peach" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0" stopColor={C.apricot} />
        <stop offset="1" stopColor={C.peach} />
      </linearGradient>
    </defs>
    <circle cx="50" cy="50" r="50" fill="url(#peach)" />
    {/* 走勢線＋箭頭 */}
    <polyline points="24,66 41,50 52,59 72,37" fill="none" stroke="#fff" strokeWidth="8.5"
      strokeLinecap="round" strokeLinejoin="round" />
    <polyline points="58,35 73,35 73,50" fill="none" stroke="#fff" strokeWidth="8.5"
      strokeLinecap="round" strokeLinejoin="round" />
    {/* 星光 */}
    <path d="M80 15 Q81.6 20.4 87 22 Q81.6 23.6 80 29 Q78.4 23.6 73 22 Q78.4 20.4 80 15Z" fill="#fff" opacity="0.95" />
  </svg>
);

export const Avatar: React.FC = () => (
  <AbsoluteFill style={{background: BG, fontFamily: FONT, alignItems: 'center', justifyContent: 'center'}}>
    {/* YouTube 會裁成圓形，主體放在中央 */}
    <div style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 34}}>
      <Logo size={360} />
      <div style={{fontSize: 118, fontWeight: 900, color: C.ink, letterSpacing: 6, lineHeight: 1}}>
        24<span style={{color: C.peach}}>H</span>
      </div>
    </div>
  </AbsoluteFill>
);

export const Favicon: React.FC = () => (
  <AbsoluteFill style={{alignItems: 'center', justifyContent: 'center'}}>
    <Logo size={192} shadow={false} />
  </AbsoluteFill>
);

// 背景的淡色 K 線（固定亂數，每次輸出一樣）。
const candles = (() => {
  let seed = 7;
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  let price = 50;
  return Array.from({length: 64}, () => {
    const open = price;
    price = Math.min(85, Math.max(15, price + (rand() - 0.46) * 9));
    const high = Math.max(open, price) + rand() * 4;
    const low = Math.min(open, price) - rand() * 4;
    return {open, close: price, high, low};
  });
})();

const Candles: React.FC<{w: number; h: number; opacity: number}> = ({w, h, opacity}) => {
  const width = w / candles.length;
  const k = h / 103;
  const y = (v: number) => h - v * k;
  return (
    <svg width={w} height={h} style={{position: 'absolute', inset: 0, opacity}}>
      {candles.map((c, i) => {
        const x = i * width + width / 2;
        const color = c.close >= c.open ? C.up : C.down;
        return (
          <g key={i}>
            <line x1={x} x2={x} y1={y(c.high)} y2={y(c.low)} stroke={color} strokeWidth={Math.max(2, w / 850)} />
            <rect x={x - width * 0.3} width={width * 0.6} y={y(Math.max(c.open, c.close))}
              height={Math.max(3, Math.abs(c.open - c.close) * k)} fill={color} rx={3} />
          </g>
        );
      })}
    </svg>
  );
};

const SLOTS = [
  ['早上', '美股收盤'],
  ['07:30', '長影片'],
  ['14:00', '台股收盤'],
];

const Chip: React.FC<{time: string; label: string; size: number}> = ({time, label, size}) => (
  <div style={{
    display: 'flex', gap: size * 0.45, alignItems: 'baseline', padding: `${size * 0.38}px ${size * 0.7}px`,
    borderRadius: 999, whiteSpace: 'nowrap', background: '#ffffff', border: `2px solid ${C.line}`,
    boxShadow: '0 6px 18px rgba(74,143,209,0.10)', fontSize: size, fontWeight: 700, color: C.ink,
  }}>
    <span style={{color: C.deep}}>{time}</span>{label}
  </div>
);

// 橫幅只放標誌、名稱（可加一句標語）和一條貫穿左右的股價線。
// 電腦只看得到中間 2560×423、手機只看得到中央 1546×423，內容都放在 y 509～931 之間。
const TREND: [number, number][] = [[0, 892], [600, 892], [680, 850], [740, 884], [820, 872], [1160, 872], [1240, 826], [1300, 862], [1380, 850],
  [1720, 850], [1800, 800], [1860, 836], [1960, 790], [2560, 790]];
const PEAKS: [number, number][] = [[680, 850], [1240, 826], [1800, 800]];
export const Banner: React.FC<{slogan?: string}> = ({slogan}) => (
  <AbsoluteFill style={{background: BG, fontFamily: FONT, color: C.ink}}>
    <svg width={2560} height={1440} style={{position: 'absolute', inset: 0}}>
      <defs>
        <pattern id="dots" width="24" height="24" patternUnits="userSpaceOnUse"><circle cx="12" cy="12" r="3.4" fill={C.peach} /></pattern>
        <radialGradient id="fade" cx="1" cy="1" r="0.75"><stop offset="0" stopColor="#fff" /><stop offset="1" stopColor="#000" /></radialGradient>
        <mask id="corner"><rect x="1100" y="560" width="1460" height="880" fill="url(#fade)" /></mask>
        <linearGradient id="trend" x1="0" x2="1"><stop offset="0" stopColor={C.apricot} /><stop offset="1" stopColor={C.peach} /></linearGradient>
      </defs>
      <rect x="1100" y="560" width="1460" height="880" fill="url(#dots)" mask="url(#corner)" opacity={0.32} />
      <polyline points={TREND.map((p) => p.join(',')).join(' ')} fill="none" stroke="url(#trend)" strokeWidth={10} strokeLinejoin="round" />
      {PEAKS.map(([x, y]) => <circle key={x} cx={x} cy={y} r={17} fill="#fff" stroke={C.peach} strokeWidth={9} />)}
    </svg>
    <div style={{position: 'absolute', left: 507, width: 1546, top: slogan ? 528 : 545, height: slogan ? 250 : 230,
      display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 48}}>
      <Logo size={slogan ? 220 : 210} />
      <div style={{display: 'flex', flexDirection: 'column', gap: 26}}>
        <div style={{fontSize: slogan ? 144 : 168, fontWeight: 900, lineHeight: 1, letterSpacing: 4, whiteSpace: 'nowrap'}}>
          美股觀測站<span style={{color: C.peach, fontSize: slogan ? 100 : 116, marginLeft: 18}}>24H</span>
        </div>
        {slogan && <div style={{fontSize: 64, color: C.muted, fontWeight: 700, letterSpacing: 6, lineHeight: 1}}>{slogan}</div>}
      </div>
    </div>
  </AbsoluteFill>
);

// Facebook 粉絲專頁封面。手機會裁掉左右、電腦左下角會被大頭貼蓋到，所以文字集中在中間偏上。
export const FacebookCover: React.FC = () => (
  <AbsoluteFill style={{background: BG, fontFamily: FONT, color: C.ink}}>
    <Candles w={1640} h={624} opacity={0.1} />
    <div style={{position: 'absolute', inset: 0, background: 'radial-gradient(ellipse at 50% 45%, rgba(246,251,255,0.96) 35%, transparent 75%)'}} />
    <div style={{position: 'absolute', inset: '0 0 60px', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 26}}>
      <div style={{display: 'flex', alignItems: 'center', gap: 28, fontSize: 60, fontWeight: 900, letterSpacing: 2}}>
        <Logo size={110} /><span>美股觀測站<span style={{color: C.peach, marginLeft: 14}}>24H</span></span>
      </div>
      <div style={{fontSize: 108, fontWeight: 900, lineHeight: 1.2, textAlign: 'center', whiteSpace: 'nowrap'}}>每天帶你看懂美股</div>
      <div style={{fontSize: 42, color: C.muted, fontWeight: 700}}>盤後分析・焦點個股・台股影響</div>
    </div>
  </AbsoluteFill>
);

// 網站分享到 LINE、Facebook、Threads 時的預覽圖。
export const Share: React.FC = () => (
  <AbsoluteFill style={{background: BG, fontFamily: FONT, color: C.ink}}>
    <Candles w={1200} h={630} opacity={0.12} />
    <div style={{position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', gap: 44, padding: '0 90px'}}>
      <Logo size={190} />
      <div style={{display: 'flex', flexDirection: 'column', gap: 18}}>
        <div style={{fontSize: 76, fontWeight: 900, lineHeight: 1.05, letterSpacing: 2}}>
          美股 24 小時<br />觀測站
        </div>
        <div style={{fontSize: 30, color: C.muted, fontWeight: 600}}>美股收盤、費半、台股重點每天更新</div>
        <div style={{display: 'flex', gap: 10, marginTop: 6}}>
          {SLOTS.map(([time, label]) => <Chip key={time} time={time} label={label} size={20} />)}
        </div>
      </div>
    </div>
  </AbsoluteFill>
);

// 節日祝福（scripts/greetings.py），沒有節日就不顯示
export const Greeting: React.FC<{text: string; size: number}> = ({text, size}) => (
  <div style={{display: 'inline-flex', alignItems: 'center', gap: size * 0.4, background: '#ffffff', border: '3px solid #ff8a5c', color: '#b34a1f', borderRadius: 999,
    padding: `${size * 0.32}px ${size * 0.8}px`, fontSize: size, fontWeight: 900, whiteSpace: 'nowrap'}}>
    <svg width={size} height={size} viewBox="0 0 24 24"><path d="M12 0 L14.8 9.2 L24 12 L14.8 14.8 L12 24 L9.2 14.8 L0 12 L9.2 9.2 Z" fill="#ff8a5c" /></svg>
    {text}
  </div>
);

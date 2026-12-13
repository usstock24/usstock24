import React from 'react';
import {AbsoluteFill} from 'remotion';

// YouTube 頻道大頭貼（800×800）與橫幅（2560×1440），配色與網站相同。
const C = {bg: '#0a101b', line: '#233147', ink: '#eff5ff', muted: '#a3b3ca', blue: '#79aaff', up: '#50dfb5', down: '#fb8295'};
const FONT = '"PingFang TC", "Heiti TC", "Microsoft JhengHei", "Noto Sans CJK TC", "Noto Sans TC", system-ui, sans-serif';
const BG = `radial-gradient(ellipse at 75% 0%, #1d3358 0%, transparent 60%), ${C.bg}`;

const Logo: React.FC<{size: number}> = ({size}) => (
  <div style={{
    width: size, height: size, borderRadius: size * 0.24, background: C.blue, color: C.bg,
    display: 'flex', alignItems: 'center', justifyContent: 'center',
    fontSize: size * 0.72, fontWeight: 900, lineHeight: 1,
  }}>
    ↗
  </div>
);

export const Avatar: React.FC = () => (
  <AbsoluteFill style={{background: BG, fontFamily: FONT, alignItems: 'center', justifyContent: 'center'}}>
    {/* YouTube 會裁成圓形，主體放在中央 */}
    <div style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 26}}>
      <Logo size={330} />
      <div style={{fontSize: 120, fontWeight: 900, color: C.ink, letterSpacing: 6, lineHeight: 1}}>
        24<span style={{color: C.blue}}>H</span>
      </div>
    </div>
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

const Candles: React.FC = () => {
  const width = 2560 / candles.length;
  const y = (v: number) => 1440 - v * 14;
  return (
    <svg width={2560} height={1440} style={{position: 'absolute', inset: 0, opacity: 0.16}}>
      {candles.map((c, i) => {
        const x = i * width + width / 2;
        const color = c.close >= c.open ? C.up : C.down;
        return (
          <g key={i}>
            <line x1={x} x2={x} y1={y(c.high)} y2={y(c.low)} stroke={color} strokeWidth={3} />
            <rect x={x - width * 0.3} width={width * 0.6} y={y(Math.max(c.open, c.close))}
              height={Math.max(4, Math.abs(c.open - c.close) * 14)} fill={color} rx={3} />
          </g>
        );
      })}
    </svg>
  );
};

const SLOTS = [
  ['07:00', '美股收盤'],
  ['07:30', '長影片'],
  ['14:00', '台股收盤'],
  ['19:00', '今日焦點'],
  ['開盤前', '美股重點'], // 夏令 21:00、冬令 22:00，不寫死時間就不用換季改圖
];

export const Banner: React.FC = () => (
  <AbsoluteFill style={{background: BG, fontFamily: FONT, color: C.ink}}>
    <Candles />
    {/* 中央暗帶，讓標題不被背景 K 線干擾 */}
    <div style={{position: 'absolute', inset: 0, background:
      'linear-gradient(180deg, transparent 22%, rgba(10,16,27,0.92) 36%, rgba(10,16,27,0.92) 64%, transparent 78%)'}} />
    {/* 所有裝置都看得到的安全區：中央 1546×423 */}
    <div style={{
      position: 'absolute', left: (2560 - 1546) / 2, top: (1440 - 423) / 2, width: 1546, height: 423,
      display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 48,
    }}>
      <Logo size={230} />
      <div style={{display: 'flex', flexDirection: 'column', gap: 22}}>
        <div style={{fontSize: 118, fontWeight: 900, lineHeight: 1, letterSpacing: 4}}>
          美股觀測站<span style={{color: C.blue, fontSize: 84, marginLeft: 14}}>24H</span>
        </div>
        <div style={{fontSize: 46, color: C.muted, fontWeight: 600}}>每天 4 支 Shorts・每週 6 支長影片・usstock24.net</div>
        <div style={{display: 'flex', gap: 14, marginTop: 8}}>
          {SLOTS.map(([time, label]) => (
            <div key={time} style={{
              display: 'flex', gap: 12, alignItems: 'baseline', padding: '10px 14px', borderRadius: 14, whiteSpace: 'nowrap',
              background: 'rgba(16, 25, 39, 0.9)', border: `2px solid ${C.line}`, fontSize: 27, fontWeight: 700,
            }}>
              <span style={{color: C.blue}}>{time}</span>{label}
            </div>
          ))}
        </div>
      </div>
    </div>
  </AbsoluteFill>
);

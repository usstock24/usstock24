import React from 'react';
import {AbsoluteFill} from 'remotion';
import {Logo} from './Brand';
import type {FocusProps} from './Focus';
import {C, FONT} from './Longform';
import {Arrow, setRedUp, tint} from './trend';

// 新版平日長影片的封面候選（1280×720）。K 線用主角近 3 個月的日線：紅漲綠跌。
type Bar = [string, number, number, number, number]; // 日期、開、高、低、收
export type CoverProps = FocusProps & {bars: Bar[]; code: string};

const NAVY = '#10263b';
const Dark = {up: '#ff5a66', down: '#27c08a', grid: 'rgba(255,255,255,.09)', text: 'rgba(255,255,255,.62)'};
const units = (text: string) => [...text].reduce((n, ch) => n + (ch.charCodeAt(0) < 256 ? 0.58 : 1), 0);
const fit = (lines: string[], width: number, max: number) => Math.min(max, Math.floor(width / Math.max(1, ...lines.map(units))));

const Candles: React.FC<{bars: Bar[]; width: number; height: number; dark?: boolean; count?: number}> = ({bars, width, height, dark, count = 44}) => {
  const rows = bars.slice(-count);
  const hi = Math.max(...rows.map((b) => b[2])), lo = Math.min(...rows.map((b) => b[3]));
  const y = (v: number) => (hi - v) / (hi - lo) * height;
  const right = 74;
  const step = (width - right) / rows.length;
  const unit = [1, 2, 5, 10, 20, 50, 100, 200, 500].find((s) => (hi - lo) / s <= 5) ?? 1000;
  const ticks = Array.from({length: 12}, (_, i) => (Math.ceil(lo / unit) + i) * unit).filter((v) => v < hi);
  const grid = dark ? Dark.grid : '#dfe8f0', text = dark ? Dark.text : C.muted;
  const last = rows[rows.length - 1];
  const paint = (up: boolean) => (dark ? (up ? Dark.up : Dark.down) : tint(up ? 1 : -1));
  return (
    <svg width={width} height={height} style={{display: 'block', overflow: 'visible'}}>
      {ticks.map((v) => (
        <g key={v}>
          <line x1={0} x2={width - right + 8} y1={y(v)} y2={y(v)} stroke={grid} strokeWidth={2} />
          {Math.abs(y(v) - y(last[4])) > 30 && <text x={width - right + 18} y={y(v) + 8} fontSize={24} fill={text} fontFamily={FONT}>{v}</text>}
        </g>
      ))}
      {rows.map((b, i) => {
        const color = paint(b[4] >= b[1]), x = i * step + step / 2;
        return (
          <g key={b[0]}>
            <line x1={x} x2={x} y1={y(b[2])} y2={y(b[3])} stroke={color} strokeWidth={2.5} />
            <rect x={x - step * 0.34} y={y(Math.max(b[1], b[4]))} width={step * 0.68} height={Math.max(3, Math.abs(y(b[1]) - y(b[4])))} fill={color} rx={1} />
          </g>
        );
      })}
      <rect x={width - right + 8} y={y(last[4]) - 20} width={72} height={40} rx={6} fill={paint(last[4] >= last[1])} />
      <text x={width - right + 44} y={y(last[4]) + 9} textAnchor="middle" fontSize={25} fontWeight={800} fill="#fff" fontFamily={FONT}>{Math.round(last[4])}</text>
    </svg>
  );
};

const Brand: React.FC<{color?: string}> = ({color = C.ink}) => (
  <span style={{display: 'flex', alignItems: 'center', gap: 12, fontSize: 30, fontWeight: 800, color, whiteSpace: 'nowrap'}}>
    <Logo size={44} shadow={false} />美股觀測站 <span style={{color: '#ff8a5c'}}>24H</span>
  </span>
);
const shortDate = (label: string) => label.replace(/^\d+ 年 /, '').replace(/ 月 /, '/').replace(/ 日 /, ' ');
const Move: React.FC<{v: number; size: number; color: string}> = ({v, size, color}) => (
  <span style={{fontSize: size, fontWeight: 900, color, display: 'inline-flex', alignItems: 'center', gap: size * 0.14, lineHeight: 1, whiteSpace: 'nowrap'}}>
    <Arrow up={v > 0} />{Math.abs(v).toFixed(2)}%
  </span>
);
const Top: React.FC<{p: CoverProps; dark?: boolean}> = ({p, dark}) => (
  <div style={{position: 'absolute', top: 46, left: 64, right: 64, display: 'flex', justifyContent: 'space-between', alignItems: 'center'}}>
    <Brand color={dark ? '#fff' : C.ink} />
    <span style={{fontSize: 28, color: dark ? Dark.text : C.muted, fontWeight: 600}}>{p.series}　{shortDate(p.dateLabel)}</span>
  </div>
);

// A 深色看盤：整面深藍，右側 K 線，左側問句。
export const CoverA: React.FC<CoverProps> = (p) => {
  setRedUp(true);
  return (
    <AbsoluteFill style={{background: `linear-gradient(120deg, #0c1d2e 0%, ${NAVY} 55%, #17364f 100%)`, color: '#fff', fontFamily: FONT}}>
      <Top p={p} dark />
      <div style={{position: 'absolute', left: 64, top: 186}}>
        <div style={{display: 'flex', alignItems: 'center', gap: 22, fontSize: 52, fontWeight: 800}}>{p.hero.name}<Move v={p.hero.change} size={64} color={p.hero.change > 0 ? Dark.up : Dark.down} /></div>
        <div style={{width: 72, height: 7, background: '#ff8a5c', margin: '34px 0 22px'}} />
        <div style={{fontSize: fit(p.question, 530, 100), fontWeight: 900, lineHeight: 1.26, whiteSpace: 'nowrap'}}>{p.question.map((t) => <div key={t}>{t}</div>)}</div>
      </div>
      <div style={{position: 'absolute', right: 56, top: 186}}><Candles bars={p.bars} width={590} height={400} dark count={40} /></div>
    </AbsoluteFill>
  );
};

// B 左右分割：左邊深藍放問句，右邊白底放漲跌幅與 K 線。
export const CoverB: React.FC<CoverProps> = (p) => {
  setRedUp(true);
  return (
    <AbsoluteFill style={{background: '#fff', color: C.ink, fontFamily: FONT, display: 'grid', gridTemplateColumns: '610px 1fr'}}>
      <div style={{background: NAVY, color: '#fff', padding: '46px 0 50px 64px', display: 'flex', flexDirection: 'column', justifyContent: 'space-between'}}>
        <Brand color="#fff" />
        <div style={{fontSize: fit(p.question, 490, 98), fontWeight: 900, lineHeight: 1.26, whiteSpace: 'nowrap'}}>
          <div style={{width: 72, height: 7, background: '#ff8a5c', marginBottom: 26}} />
          {p.question.map((t) => <div key={t}>{t}</div>)}
        </div>
        <span style={{fontSize: 28, fontWeight: 600, color: Dark.text}}>{p.series}　{shortDate(p.dateLabel)}</span>
      </div>
      <div style={{padding: '56px 56px 0'}}>
        <div style={{fontSize: 52, fontWeight: 800}}>{p.hero.name}<span style={{fontSize: 30, color: C.muted, marginLeft: 16}}>{p.code}</span></div>
        <div style={{margin: '14px 0 44px'}}><Move v={p.hero.change} size={100} color={tint(p.hero.change)} /></div>
        <Candles bars={p.bars} width={556} height={310} count={40} />
      </div>
    </AbsoluteFill>
  );
};

// C 財經雜誌：白底、上方細線與欄目名稱，問句一行到底，下方整排 K 線。
export const CoverC: React.FC<CoverProps> = (p) => {
  setRedUp(true);
  const headline = p.question.join('');
  return (
    <AbsoluteFill style={{background: '#fbfcfe', color: C.ink, fontFamily: FONT}}>
      <div style={{position: 'absolute', top: 0, left: 0, right: 0, height: 12, background: 'linear-gradient(90deg, #ff8a5c, #ffc178)'}} />
      <Top p={p} />
      <div style={{position: 'absolute', top: 116, left: 64, right: 64, height: 2, background: C.line}} />
      <div style={{position: 'absolute', top: 148, left: 64, right: 64}}>
        <div style={{display: 'flex', alignItems: 'center', gap: 22, fontSize: 50, fontWeight: 800}}>{p.hero.name}<Move v={p.hero.change} size={60} color={tint(p.hero.change)} /></div>
        <div style={{fontSize: fit([headline], 1130, 118), fontWeight: 900, lineHeight: 1.2, marginTop: 14, whiteSpace: 'nowrap', letterSpacing: 2}}>{headline}</div>
      </div>
      <div style={{position: 'absolute', left: 64, bottom: 44}}><Candles bars={p.bars} width={1152} height={250} count={62} /></div>
    </AbsoluteFill>
  );
};

// D 重點數據：問句在上，下面三格關鍵數字。
export const CoverD: React.FC<CoverProps> = (p) => {
  setRedUp(true);
  const headline = p.question.join('');
  const cells = [{value: `${p.hero.change > 0 ? '▲' : '▼'} ${Math.abs(p.hero.change).toFixed(2)}%`, label: `${p.hero.name}昨晚收盤`}, ...p.why.figures].slice(0, 3);
  return (
    <AbsoluteFill style={{background: `linear-gradient(180deg, ${NAVY} 0 440px, #eef3f8 440px)`, color: '#fff', fontFamily: FONT}}>
      <Top p={p} dark />
      <div style={{position: 'absolute', top: 164, left: 64, right: 64}}>
        <div style={{fontSize: 46, fontWeight: 700, color: '#ffc178'}}>{p.hero.name}為什麼大跌？</div>
        <div style={{fontSize: fit([headline], 1130, 118), fontWeight: 900, lineHeight: 1.2, marginTop: 8, whiteSpace: 'nowrap', letterSpacing: 2}}>{headline}</div>
      </div>
      <div style={{position: 'absolute', left: 64, right: 64, bottom: 78, display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 24}}>
        {cells.map((f) => {
          const v = f.value.startsWith('▲') ? 1 : f.value.startsWith('▼') ? -1 : 0;
          return (
            <div key={f.label} style={{background: '#fff', borderRadius: 14, padding: '34px 28px 30px', boxShadow: '0 10px 30px rgba(16,38,59,.16)', borderTop: `8px solid ${v ? tint(v) : C.muted}`, whiteSpace: 'nowrap'}}>
              <div style={{fontSize: 62, fontWeight: 900, color: v ? tint(v) : C.ink, display: 'flex', alignItems: 'center', gap: 12, lineHeight: 1.1}}>
                {v !== 0 && <Arrow up={v > 0} />}{f.value.replace(/^[▲▼]\s*/, '')}
              </div>
              <div style={{fontSize: 30, fontWeight: 700, color: C.muted, marginTop: 14}}>{f.label}</div>
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

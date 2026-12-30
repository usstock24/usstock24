import React from 'react';
import {AbsoluteFill} from 'remotion';
import {Logo} from './Brand';
import type {FocusProps} from './Focus';
import {C, FONT} from './Longform';
import {Arrow, setRedUp, tint} from './trend';

// 新版平日長影片的封面（1280×720）。K 線用主角近 3 個月的日線：紅漲綠跌。
export type Bar = [string, number, number, number, number]; // 日期、開、高、低、收

const BACKGROUND = `radial-gradient(ellipse at 82% 0%, #dcefff 0%, transparent 58%), radial-gradient(ellipse at 8% 100%, #ffe9dc 0%, transparent 55%), ${C.bg}`;
const units = (text: string) => [...text].reduce((n, ch) => n + (ch.charCodeAt(0) < 256 ? 0.58 : 1), 0);
export const fit = (lines: string[], width: number, max: number) => Math.min(max, Math.floor(width / Math.max(1, ...lines.map(units))));

export const Candles: React.FC<{bars: Bar[]; width: number; height: number; count?: number; shown?: number}> = ({bars, width, height, count = 40, shown = 1}) => {
  const rows = bars.slice(-count);
  const hi = Math.max(...rows.map((b) => b[2])), lo = Math.min(...rows.map((b) => b[3]));
  const y = (v: number) => (hi - v) / (hi - lo) * height;
  const right = 74;
  const step = (width - right) / rows.length;
  const unit = [1, 2, 5, 10, 20, 50, 100, 200, 500].find((s) => (hi - lo) / s <= 5) ?? 1000;
  const ticks = Array.from({length: 12}, (_, i) => (Math.ceil(lo / unit) + i) * unit).filter((v) => v < hi);
  const last = rows[rows.length - 1];
  const paint = (up: boolean) => tint(up ? 1 : -1);
  return (
    <svg width={width} height={height} style={{display: 'block', overflow: 'visible'}}>
      {ticks.map((v) => (
        <g key={v}>
          <line x1={0} x2={width - right + 8} y1={y(v)} y2={y(v)} stroke="#d5e2ed" strokeWidth={2} />
          {Math.abs(y(v) - y(last[4])) > 30 && <text x={width - right + 18} y={y(v) + 8} fontSize={24} fill={C.muted} fontFamily={FONT}>{v}</text>}
        </g>
      ))}
      {rows.slice(0, Math.max(1, Math.ceil(rows.length * shown))).map((b, i) => {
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
export const Move: React.FC<{v: number; size: number; color: string}> = ({v, size, color}) => (
  <span style={{fontSize: size, fontWeight: 900, color, display: 'inline-flex', alignItems: 'center', gap: size * 0.14, lineHeight: 1, whiteSpace: 'nowrap'}}>
    <Arrow up={v > 0} />{Math.abs(v).toFixed(2)}%
  </span>
);
const Top: React.FC<{p: FocusProps}> = ({p}) => (
  <div style={{position: 'absolute', top: 46, left: 64, right: 64, display: 'flex', justifyContent: 'space-between', alignItems: 'center'}}>
    <Brand />
    <span style={{fontSize: 28, color: C.muted, fontWeight: 600}}>{p.series}　{shortDate(p.dateLabel)}</span>
  </div>
);

const Left: React.FC<{p: FocusProps}> = ({p}) => (
  <div style={{position: 'absolute', left: 64, top: 186}}>
    <div style={{display: 'flex', alignItems: 'center', gap: 22, fontSize: 52, fontWeight: 800, whiteSpace: 'nowrap'}}>{p.hero.name}<Move v={p.hero.change} size={64} color={tint(p.hero.change)} /></div>
    <div style={{width: 72, height: 7, borderRadius: 4, background: 'linear-gradient(90deg, #ff8a5c, #ffc178)', margin: '34px 0 22px'}} />
    <div style={{fontSize: fit(p.question, 530, 100), fontWeight: 900, lineHeight: 1.26, whiteSpace: 'nowrap'}}>{p.question.map((t) => <div key={t}>{t}</div>)}</div>
  </div>
);

// 右側是主角近兩個月的 K 線；拿不到股價時只放文字。
export const CoverPlain: React.FC<FocusProps> = (p) => (setRedUp(p.redUp), (
  <AbsoluteFill style={{background: BACKGROUND, color: C.ink, fontFamily: FONT}}>
    <Top p={p} /><Left p={p} />
    {p.hero.bars.length > 1 && <div style={{position: 'absolute', right: 56, top: 186}}><Candles bars={p.hero.bars} width={590} height={400} /></div>}
  </AbsoluteFill>
));
export const CoverCard: React.FC<FocusProps> = (p) => (setRedUp(p.redUp), (
  <AbsoluteFill style={{background: BACKGROUND, color: C.ink, fontFamily: FONT}}>
    <Top p={p} /><Left p={p} />
    {p.hero.bars.length > 1 && (
      <div style={{position: 'absolute', right: 56, top: 150, background: '#fff', border: `2px solid ${C.line}`, borderRadius: 28, boxShadow: '0 12px 34px rgba(74,143,209,.16)', padding: '28px 34px 34px'}}>
        <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 26, fontSize: 28, fontWeight: 700, color: C.muted}}>
          <span>{p.hero.name}{p.hero.code && ` ${p.hero.code}`}</span><span style={{fontSize: 24, fontWeight: 600}}>近兩個月</span>
        </div>
        <Candles bars={p.hero.bars} width={530} height={350} />
      </div>
    )}
  </AbsoluteFill>
));

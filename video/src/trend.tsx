import React from 'react';

// 漲跌的顏色與符號。2026/12/28 起改用台灣習慣的紅漲綠跌加 ▲▼（redUp＝true，由 scripts/slots.py 的 red_up 依時段日期決定）；
// 之前的時段（含重做舊影片）維持綠漲紅跌加正負號。每次輸出只有一份 props，所以由最外層元件設定一次即可。
let redUp = false;
export const setRedUp = (value?: boolean) => { redUp = Boolean(value); };

const GREEN = '#0f8a63', RED = '#d63a58', TW_RED = '#d92d3a', FLAT = '#5f7689';
export const tint = (v: number) => (redUp ? (v > 0 ? TW_RED : v < 0 ? GREEN : FLAT) : v >= 0 ? GREEN : RED);
// 訂閱按鈕：上漲是紅色以後改用深藍，才不會和漲幅混在一起
export const subscribeColor = () => (redUp ? '#23384a' : '#d92d3a');

// 三角形用 SVG 畫，不受字型影響；大小與顏色跟著文字。
export const Arrow: React.FC<{up: boolean; style?: React.CSSProperties}> = ({up, style}) => (
  <svg viewBox="0 0 10 9" style={{height: '0.5em', width: '0.56em', overflow: 'visible', ...style}}>
    <path d={up ? 'M5 0 L10 9 L0 9 Z' : 'M0 0 L10 0 L5 9 Z'} fill="currentColor" />
  </svg>
);

// 漲跌幅。
export const Pct: React.FC<{v: number}> = ({v}) => {
  if (!redUp) return <>{`${v >= 0 ? '+' : ''}${v.toFixed(2)}%`}</>;
  return (
    <span style={{whiteSpace: 'nowrap'}}>
      {v !== 0 && <Arrow up={v > 0} style={{marginRight: '0.14em', verticalAlign: '0.1em'}} />}
      {Math.abs(v).toFixed(2)}%
    </span>
  );
};

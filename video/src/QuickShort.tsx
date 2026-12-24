import React from 'react';
import {AbsoluteFill, Easing, interpolate, Sequence, useCurrentFrame} from 'remotion';
import {Greeting, Logo} from './Brand';
import {Pct, setRedUp, subscribeColor, tint} from './trend';

// 新版 Shorts（1080×1920）：一支只講一件事，畫面以數字與圖表為主。由 scripts/quick_short.py 決定內容、make_video.py 輸出。
const C = {bg: '#f6fbff', panel: '#ffffff', line: '#dceaf5', ink: '#23384a', muted: '#5f7689', blue: '#e8703f'};
const SHADOW = '0 10px 30px rgba(74,143,209,0.12)';
const FONT = '"PingFang TC", "Heiti TC", "Microsoft JhengHei", "Noto Sans CJK TC", "Noto Sans TC", system-ui, sans-serif';

type Caption = {text: string; from: number; to: number};
type Line = {values: number[]; note: string; level?: number};
type Card = {label: string; value: string; note: string; change?: number};
type Visual =
  | {kind: 'contrast'; cards: Card[]; link?: string}
  | {kind: 'line'; label: string; value: number; digits: number; unit: string; change?: number; chart: Line}
  | {kind: 'end'; label: string; title: string; when: string; greeting?: string}
  | {kind: 'bars'; items: {name: string; when: string; change: number}[]};
type Scene = {key: string; frames: number; headline: string; visual: Visual; captions: Caption[]};
export type QuickShortProps = {slotLabel: string; series: string; dataTime: string; scenes: Scene[]; redUp?: boolean};

const ease = (frame: number, from: number, length: number) => interpolate(frame, [from, from + length], [0, 1], {
  extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic),
});

// 依詞語折行，不把「甲骨文」這種詞拆成兩行；標點跟著前一個詞。
const segmenter = new (Intl as any).Segmenter('zh-Hant', {granularity: 'word'});
// 斷詞字典不一定認得的公司與專有名詞
const NAMES = /(甲骨文|台積電|聯發科|南亞科|台塑化|日月光|富邦金|台達電|輝達|博通|美光|特斯拉|費半|費城半導體|那斯達克|道瓊|標普|聯準會|殖利率|長影片|七點半|能不能|站回|站上|跌破|突破|收漲|收跌|\d[\d,.]*\s?%?)/;
const phrases = (text: string): string[] => {
  const words: string[] = text.split(NAMES).filter(Boolean).flatMap((chunk) => (
    NAMES.test(chunk) ? [chunk] : Array.from(segmenter.segment(chunk), (s: any) => s.segment as string)));
  return words.reduce<string[]>((out, word) => {
    if (out.length && /^[，。、；：！？」）\s%]/.test(word)) out[out.length - 1] += word;
    else out.push(word);
    return out;
  }, []);
};

const LineChart: React.FC<{chart: Line; delay: number}> = ({chart, delay}) => {
  const frame = useCurrentFrame();
  const w = 920, h = 400;
  const all = chart.level === undefined ? chart.values : [...chart.values, chart.level];
  const lo = Math.min(...all), hi = Math.max(...all);
  const y = (v: number) => h - 20 - (v - lo) / (hi - lo || 1) * (h - 40);
  const x = (i: number) => 10 + i / (chart.values.length - 1) * (w - 40);
  const at = ease(frame, delay, 36) * (chart.values.length - 1);
  const whole = Math.floor(at), part = at - whole;
  const pts = chart.values.slice(0, whole + 1).map((v, i) => [x(i), y(v)]);
  if (part > 0) pts.push([x(at), y(chart.values[whole] + (chart.values[whole + 1] - chart.values[whole]) * part)]);
  const last = pts[pts.length - 1];
  const path = pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');
  return (
    <div>
      <svg width={w} height={h} style={{overflow: 'visible', display: 'block'}}>
        {chart.level !== undefined && (
          <line x1={0} x2={w} y1={y(chart.level)} y2={y(chart.level)} stroke={C.blue} strokeWidth={4} strokeDasharray="16 12" opacity={ease(frame, delay + 24, 12)} />
        )}
        <path d={`${path} L${last[0]},${h} L${x(0)},${h} Z`} fill={C.blue} opacity={0.12} />
        <path d={path} fill="none" stroke={C.ink} strokeWidth={8} strokeLinejoin="round" strokeLinecap="round" />
        <circle cx={last[0]} cy={last[1]} r={25 + Math.sin(frame / 5) * 4} fill={C.blue} opacity={0.25} />
        <circle cx={last[0]} cy={last[1]} r={13} fill={C.blue} />
      </svg>
      <div style={{fontSize: 32, color: C.muted, marginTop: 20}}>{chart.note}</div>
    </div>
  );
};

// 開場：滑到的第一格就要看到最大的數字。主角（第二張卡）整塊塗滿漲跌色、白色大字，對照的那張縮小放上面。
const HookBody: React.FC<{cards: Card[]; link?: string}> = ({cards, link}) => {
  const frame = useCurrentFrame();
  const [other, hero] = cards;
  const size = hero.value.length >= 7 ? 200 : 226;
  const color = hero.change === undefined ? C.blue : tint(hero.change);
  // 一開始微微放大再收回，抓住視線；第一格的內容已經完整
  const punch = 1 + 0.07 * (1 - ease(frame, 0, 12)) + 0.05 * Math.sin(Math.PI * interpolate(frame, [36, 54], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}));
  return (
    <div>
      <div style={{display: 'flex', alignItems: 'center', justifyContent: 'space-between', background: C.panel, border: `3px solid ${C.line}`, borderRadius: 30, padding: '16px 40px', boxShadow: SHADOW}}>
        <span>
          <span style={{display: 'block', fontSize: 48, fontWeight: 800}}>{other.label}</span>
          <span style={{display: 'block', fontSize: 30, color: C.muted}}>{other.note}</span>
        </span>
        <span style={{fontSize: 92, fontWeight: 900, whiteSpace: 'nowrap', color: other.change === undefined ? C.ink : tint(other.change)}}>{other.change === undefined ? other.value : <Pct v={other.change} />}</span>
      </div>
      <div style={{fontSize: 38, fontWeight: 800, color: C.blue, textAlign: 'center', height: link ? 62 : 40, lineHeight: '62px'}}>{link ? `↓ ${link}` : ''}</div>
      <div style={{background: color, color: '#fff', borderRadius: 44, padding: '34px 40px 38px', textAlign: 'center', boxShadow: `0 24px 60px ${color}55`, transform: `scale(${punch})`}}>
        <div style={{fontSize: 80, fontWeight: 900, lineHeight: 1.2, whiteSpace: 'nowrap'}}>{hero.label}</div>
        <div style={{fontSize: size, fontWeight: 900, lineHeight: 1.08, letterSpacing: -6, whiteSpace: 'nowrap'}}>{hero.change === undefined ? hero.value : <Pct v={hero.change} />}</div>
        <div style={{fontSize: 38, fontWeight: 700, opacity: 0.95, marginTop: 6}}>{hero.note}</div>
      </div>
    </div>
  );
};

const VisualBody: React.FC<{visual: Visual; first?: boolean}> = ({visual, first}) => {
  const frame = useCurrentFrame();
  if (first && visual.kind === 'contrast' && visual.cards.length === 2) return <HookBody cards={visual.cards} link={visual.link} />;
  if (visual.kind === 'contrast') {
    // 第一格就要完整（也是封面），只讓下方數字輕輕放大一次。
    const pop = 1 + 0.12 * Math.sin(Math.PI * interpolate(frame, [34, 52], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}));
    return (
      <div style={{display: 'flex', flexDirection: 'column', gap: 30}}>
        {visual.cards.map((card, i) => (
          <React.Fragment key={i}>
          {i === 1 && visual.link && <div style={{fontSize: 38, fontWeight: 800, color: C.blue, textAlign: 'center', margin: '-8px 0'}}>↓ {visual.link}</div>}
          <div style={{background: C.panel, border: `3px solid ${i ? C.blue : C.line}`, borderRadius: 36, padding: '34px 48px', boxShadow: SHADOW}}>
            <div style={{display: 'flex', alignItems: 'center', justifyContent: 'space-between'}}>
              <span style={{fontSize: 52, fontWeight: 800}}>{card.label}</span>
              <span style={{fontSize: card.value.length >= 7 || card.label.length >= 6 ? 112 : 136, fontWeight: 900, lineHeight: 1.1, color: card.change === undefined ? C.ink : tint(card.change), whiteSpace: 'nowrap', transform: `scale(${i ? pop : 1})`, transformOrigin: 'right center'}}>{card.change === undefined ? card.value : <Pct v={card.change} />}</span>
            </div>
            <div style={{fontSize: 34, color: C.muted, marginTop: 8}}>{card.note}</div>
          </div>
          </React.Fragment>
        ))}
      </div>
    );
  }
  if (visual.kind === 'line') {
    return (
      <>
        <div style={{fontSize: 42, color: C.muted, fontWeight: 700}}>{visual.label}</div>
        <div style={{display: 'flex', alignItems: 'baseline', gap: 22, margin: '4px 0 36px', whiteSpace: 'nowrap'}}>
          <span style={{fontSize: visual.value >= 1000 && visual.digits ? 128 : 150, fontWeight: 900, lineHeight: 1.15}}>
            {visual.value.toLocaleString('en-US', {minimumFractionDigits: visual.digits, maximumFractionDigits: visual.digits})}
          </span>
          <span style={{fontSize: 44, fontWeight: 700, color: C.muted}}>{visual.unit}</span>
          {visual.change !== undefined && <span style={{fontSize: 68, fontWeight: 900, color: tint(visual.change)}}><Pct v={visual.change} /></span>}
        </div>
        <LineChart chart={visual.chart} delay={6} />
      </>
    );
  }
  if (visual.kind === 'end') {
    const p = ease(frame, 6, 12);
    return (
      <div style={{opacity: p, transform: `translateY(${(1 - p) * 40}px)`}}>
      <div style={{background: C.panel, border: `3px solid ${C.blue}`, borderRadius: 36, padding: '44px 48px', boxShadow: SHADOW}}>
        <div style={{fontSize: 42, fontWeight: 700, color: C.muted}}>{visual.label}</div>
        <div style={{fontSize: 80, fontWeight: 900, lineHeight: 1.3, whiteSpace: 'nowrap'}}>{visual.title}</div>
        <div style={{display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginTop: 30}}>
          <span style={{fontSize: 68, fontWeight: 900, color: C.blue, whiteSpace: 'nowrap'}}>{visual.when}</span>
          <span style={{fontSize: 50, fontWeight: 900, color: '#fff', background: subscribeColor(), borderRadius: 999, padding: '18px 46px', whiteSpace: 'nowrap', transform: `scale(${1 + 0.04 * Math.sin(frame / 7)})`}}>訂閱頻道</span>
        </div>
      </div>
      {visual.greeting && <div style={{textAlign: 'center', marginTop: 48}}><Greeting text={visual.greeting} size={60} /></div>}
      </div>
    );
  }
  const max = Math.max(...visual.items.map((i) => Math.abs(i.change)), 0.01);
  return (
    <div style={{display: 'flex', flexDirection: 'column', gap: 46, marginTop: 10}}>
      {visual.items.map((item, i) => {
        const p = ease(frame, 4 + i * 10, 22);
        return (
          <div key={item.name}>
            <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 14}}>
              <span style={{fontSize: item.name.length > 8 ? 46 : 54, fontWeight: 800, whiteSpace: 'nowrap'}}>{item.name}<span style={{fontSize: 32, color: C.muted, fontWeight: 600, marginLeft: 20}}>{item.when}</span></span>
              <span style={{fontSize: 76, fontWeight: 900, color: tint(item.change)}}><Pct v={item.change} /></span>
            </div>
            <div style={{height: 44, background: '#e6eff7', borderRadius: 999, overflow: 'hidden'}}>
              <div style={{width: `${Math.abs(item.change) / max * 100 * p}%`, height: '100%', background: tint(item.change), borderRadius: 999}} />
            </div>
          </div>
        );
      })}
    </div>
  );
};

const SceneView: React.FC<{scene: Scene; first: boolean}> = ({scene, first}) => {
  const frame = useCurrentFrame();
  const p = first ? 1 : ease(frame, 0, 8);
  const caption = scene.captions.find((c) => frame >= c.from && frame < c.to);
  return (
    <>
      <div style={{position: 'absolute', top: first ? 225 : 270, left: 80, right: 80, opacity: p, transform: `translateY(${(1 - p) * 30}px)`}}>
        {scene.visual.kind === 'end' && <div style={{fontSize: 46, fontWeight: 800, color: C.blue, marginBottom: 14}}>一句話結論</div>}
        <div style={{fontSize: first ? 112 : 88, fontWeight: 900, lineHeight: first ? 1.16 : 1.2, whiteSpace: 'pre-line', marginBottom: first ? 34 : 56}}>{scene.headline}</div>
        <VisualBody visual={scene.visual} first={first} />
      </div>
      {/* 字幕放在 Shorts 介面（標題、按鈕）蓋不到的位置 */}
      {caption && (
        <div style={{position: 'absolute', top: 1345, left: 80, right: 80, height: 150, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
          <span style={{fontSize: 54, fontWeight: 800, lineHeight: 1.35, textAlign: 'center', padding: '14px 34px', borderRadius: 20, background: 'rgba(35,56,74,.9)', color: '#fff', textWrap: 'balance', wordBreak: 'keep-all'}}>
            {phrases(caption.text).map((word, i) => <React.Fragment key={i}>{i > 0 && <wbr />}{word}</React.Fragment>)}
          </span>
        </div>
      )}
    </>
  );
};

export const QuickShort: React.FC<QuickShortProps> = (props) => {
  setRedUp(props.redUp);
  const frame = useCurrentFrame();
  const total = props.scenes.reduce((sum, s) => sum + s.frames, 0);
  let start = 0;
  return (
    <AbsoluteFill style={{fontFamily: FONT, color: C.ink, background: `radial-gradient(ellipse at 82% 0%, #dcefff 0%, transparent 58%), radial-gradient(ellipse at 8% 100%, #ffe9dc 0%, transparent 55%), ${C.bg}`}}>
      <div style={{position: 'absolute', top: 0, left: 0, height: 12, width: `${frame / total * 100}%`, background: 'linear-gradient(90deg, #ffc178, #ff8a5c)'}} />
      <div style={{position: 'absolute', top: 130, left: 80, right: 80, display: 'flex', justifyContent: 'space-between', alignItems: 'center'}}>
        <span style={{fontSize: 40, fontWeight: 800, display: 'flex', alignItems: 'center', gap: 14}}><Logo size={56} shadow={false} />美股觀測站 <span style={{color: C.blue}}>24H</span></span>
        <span style={{fontSize: 36, fontWeight: 700, color: C.muted}}>{props.slotLabel}　{props.series}</span>
      </div>
      {props.scenes.map((scene, i) => {
        const from = start;
        start += scene.frames;
        return <Sequence key={scene.key} from={from} durationInFrames={scene.frames} layout="none"><SceneView scene={scene} first={i === 0} /></Sequence>;
      })}
      <div style={{position: 'absolute', top: 1525, left: 0, right: 0, textAlign: 'center', fontSize: 30, color: C.muted}}>內容僅供參考，不構成投資建議 · 資料時間 {props.dataTime}</div>
    </AbsoluteFill>
  );
};

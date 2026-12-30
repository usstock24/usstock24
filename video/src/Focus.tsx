import React from 'react';
import {AbsoluteFill, Easing, interpolate, Sequence, useCurrentFrame} from 'remotion';
import {Greeting, Logo} from './Brand';
import {C, Captions, FONT, Heading, Impacts, SHADOW, Spark, useEnter} from './Longform';
import type {Caption, Impact, IndexSeries, Mover} from './Longform';
import {Arrow, Pct, setRedUp, tint} from './trend';

// 新版平日長影片（1920×1080）：一支只講一件大事。配色與元件沿用 Longform。
type Scene = {key: string; frames: number; captions: Caption[]};
type Hero = {name: string; change: number; price?: number; history: number[]; from: string; to: string};
export type FocusProps = {
  dateLabel: string; title: string; question: string[]; series: string; marketLabel: string;
  hero: Hero; indices: IndexSeries[]; movers: Mover[];
  what: {heading: string; points: string[]; source: string};
  why: {heading: string; points: string[]; source: string; figures: {value: string; label: string}[]};
  views: {heading: string; worry: string[]; hope: string[]; source: string};
  taiwan: {heading: string; points: string[]; impacts: Impact[]};
  briefs: {heading: string; point: string; source: string}[];
  tonight: {points: string[]; takeaway: string};
  scenes: Scene[]; greeting?: string; redUp?: boolean;
};

const BACKGROUND = `radial-gradient(ellipse at 82% 0%, #dcefff 0%, transparent 58%), radial-gradient(ellipse at 8% 100%, #ffe9dc 0%, transparent 55%), ${C.bg}`;
const units = (text: string) => [...text].reduce((n, ch) => n + (ch.charCodeAt(0) < 256 ? 0.58 : 1), 0);
const fit = (lines: string[], width: number, max: number) => Math.min(max, Math.floor(width / Math.max(1, ...lines.map(units))));

// 數字前面有 ▲▼（或正負號）就依漲跌上色：紅漲綠跌，和行情表一致。
const SIGN = /^[▲▼+＋−－-]\s*/;
const direction = (value: string) => (/^[▲+＋]/.test(value) ? 1 : SIGN.test(value) ? -1 : 0);
const Figure: React.FC<{value: string}> = ({value}) => {
  const v = direction(value);
  if (!v) return <>{value}</>;
  return <span style={{color: tint(v)}}><Arrow up={v > 0} style={{marginRight: '0.16em', verticalAlign: '0.1em'}} />{value.replace(SIGN, '')}</span>;
};
// 重點文字裡的漲跌幅（例如「跌1.59%」「漲 3%～8%」）也上色。
const MOVE = /([漲跌升降挫▲▼]\s*\d[\d.]*%?(?:[～~-]\d[\d.]*)?%)/;
const Colored: React.FC<{text: string}> = ({text}) => (
  <>{text.split(MOVE).map((part, i) => (i % 2 ? <span key={i} style={{color: tint(/^[漲升▲]/.test(part) ? 1 : -1)}}>{part}</span> : part))}</>
);

const card: React.CSSProperties = {background: C.panel, border: `2px solid ${C.line}`, borderRadius: 28, boxShadow: SHADOW};

// 主角近 3 個月收盤走勢，線隨時間畫出來，最後一點標出漲跌。
const HeroChart: React.FC<{hero: Hero; width: number; height: number; delay?: number}> = ({hero, width, height, delay = 10}) => {
  const frame = useCurrentFrame();
  const lo = Math.min(...hero.history), hi = Math.max(...hero.history);
  const pts = hero.history.map((v, i) => [i / (hero.history.length - 1) * width, height - (v - lo) / (hi - lo || 1) * height]);
  const p = interpolate(frame - delay, [0, 45], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.inOut(Easing.cubic)});
  const count = Math.max(2, Math.round(p * pts.length));
  const line = pts.slice(0, count).map((pt, i) => `${i ? 'L' : 'M'}${pt[0].toFixed(1)},${pt[1].toFixed(1)}`).join(' ');
  const end = pts[count - 1];
  const color = tint(hero.change);
  return (
    <div>
      <svg width={width} height={height} style={{overflow: 'visible', display: 'block'}}>
        <path d={`${line} L${end[0]},${height + 14} L0,${height + 14} Z`} fill={color} opacity={0.1} />
        <path d={line} fill="none" stroke={color} strokeWidth={6} strokeLinejoin="round" strokeLinecap="round" />
        <circle cx={end[0]} cy={end[1]} r={12} fill={color} stroke="#fff" strokeWidth={4} />
      </svg>
      <div style={{display: 'flex', justifyContent: 'space-between', fontSize: 26, color: C.muted, marginTop: 26}}>
        <span>{hero.from}</span><span>近 3 個月收盤走勢</span><span>{hero.to}</span>
      </div>
    </div>
  );
};

const HeroCard: React.FC<{hero: Hero}> = ({hero}) => (
  <div style={{...card, ...useEnter(10), padding: '34px 44px 28px'}}>
    <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', whiteSpace: 'nowrap'}}>
      <span style={{fontSize: 46, fontWeight: 800}}>{hero.name}</span>
      {hero.price !== undefined && <span style={{fontSize: 32, color: C.muted}}>{hero.price.toLocaleString('en-US', {minimumFractionDigits: 2})} 美元</span>}
    </div>
    <div style={{fontSize: 118, fontWeight: 900, lineHeight: 1.15, color: tint(hero.change), marginBottom: hero.history.length ? 26 : 0}}><Pct v={hero.change} /></div>
    {hero.history.length > 1 && <HeroChart hero={hero} width={620} height={210} delay={18} />}
  </div>
);

const HookScene: React.FC<{props: FocusProps}> = ({props}) => {
  const {hero, question} = props;
  const chart = hero.history.length > 1;
  return (
    <div style={{display: 'grid', gridTemplateColumns: chart ? 'minmax(0, 1fr) 700px' : '1fr', gap: 80, alignItems: 'center', height: '100%'}}>
      <div>
        <div style={{...useEnter(0), display: 'flex', alignItems: 'center', gap: 24, whiteSpace: 'nowrap', fontSize: 64, fontWeight: 800}}>
          <span>{hero.name}</span><span style={{fontWeight: 900, color: tint(hero.change)}}><Pct v={hero.change} /></span>
        </div>
        <div style={{...useEnter(10), fontSize: fit(question, 900, 100), fontWeight: 900, lineHeight: 1.3, marginTop: 20, whiteSpace: 'nowrap'}}>
          {question.map((line, i) => <div key={i}>{line}</div>)}
        </div>
      </div>
      {chart && <div style={useEnter(6)}><HeroChart hero={hero} width={700} height={300} delay={12} /></div>}
    </div>
  );
};

// 四大指數與大型股放在同一個畫面，旁白只帶過指數。
const MarketScene: React.FC<{props: FocusProps}> = ({props}) => (
  <>
    <Heading label="昨晚行情" sub={props.marketLabel} />
    <div style={{display: 'grid', gridTemplateColumns: '1fr 760px', gap: 44, alignItems: 'start'}}>
      <div style={{display: 'grid', gap: 18}}>
        {props.indices.map((s, i) => (
          <div key={s.name} style={{...card, ...useEnter(6 + i * 4), padding: '16px 36px', height: 142, display: 'flex', justifyContent: 'space-between', alignItems: 'center'}}>
            <div>
              <div style={{fontSize: 36, fontWeight: 800}}>{s.name}</div>
              <div style={{fontSize: 56, fontWeight: 900, lineHeight: 1.2, color: tint(s.change)}}><Pct v={s.change} /></div>
            </div>
            <div style={{transform: 'scale(.72)', transformOrigin: 'right center'}}><Spark series={s} delay={10 + i * 4} /></div>
          </div>
        ))}
      </div>
      <div style={{...card, ...useEnter(16), padding: '22px 40px'}}>
        <div style={{fontSize: 34, fontWeight: 800, color: C.blue, marginBottom: 8}}>漲跌最大的大型股</div>
        {props.movers.slice(0, 6).map((m, i) => (
          <div key={m.code} style={{display: 'grid', gridTemplateColumns: '1fr 190px 190px', alignItems: 'center', height: 86, fontSize: 40, fontWeight: 800,
            borderTop: i ? `2px solid ${C.line}` : 'none', whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums'}}>
            <span>{m.name}</span>
            <span style={{color: tint(m.change), textAlign: 'right'}}><Pct v={m.change} /></span>
            <span style={{color: tint(m.change), textAlign: 'right'}}>{m.price.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2})}</span>
          </div>
        ))}
      </div>
    </div>
  </>
);

const Points: React.FC<{points: string[]; delay?: number; size?: number}> = ({points, delay = 14, size = 54}) => (
  <>
    {points.map((point, i) => (
      <div key={i} style={{...useEnter(delay + i * 10), display: 'flex', gap: 24, fontSize: size, fontWeight: 700, lineHeight: 1.36, marginBottom: 32}}>
        <span style={{color: C.blue}}>●</span><span><Colored text={point} /></span>
      </div>
    ))}
  </>
);
const Source: React.FC<{text: string}> = ({text}) => <div style={{...useEnter(30), fontSize: 30, color: C.muted, marginTop: 12}}>來源：{text}</div>;

const WhatScene: React.FC<{props: FocusProps}> = ({props}) => (
  <>
    <Heading label={props.what.heading} />
    <div style={{display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) 716px', gap: 56, alignItems: 'start'}}>
      <div><Points points={props.what.points} /><Source text={props.what.source} /></div>
      <HeroCard hero={props.hero} />
    </div>
  </>
);

const WhyScene: React.FC<{props: FocusProps}> = ({props}) => {
  const {figures, heading, points, source} = props.why;
  const size = fit(figures.map((f) => f.value), 1500 / figures.length, 124);
  return (
    <>
      <Heading label={heading} />
      <div style={{display: 'grid', gridTemplateColumns: `repeat(${figures.length}, 1fr)`, gap: 32, marginBottom: 48}}>
        {figures.map((f, i) => (
          <div key={i} style={{...card, ...useEnter(10 + i * 10), padding: '34px 30px', textAlign: 'center', whiteSpace: 'nowrap'}}>
            <div style={{fontSize: size, fontWeight: 900, lineHeight: 1.15}}><Figure value={f.value} /></div>
            <div style={{fontSize: 38, fontWeight: 700, color: C.muted, marginTop: 12}}>{f.label}</div>
          </div>
        ))}
      </div>
      <Points points={points} delay={40} /><Source text={source} />
    </>
  );
};

const ViewsScene: React.FC<{props: FocusProps}> = ({props}) => {
  const {views} = props;
  const sides = [
    {label: '擔心的理由', items: views.worry, background: '#eef3f8', color: '#3f5a72'},
    {label: '樂觀的理由', items: views.hope, background: '#fff0e7', color: '#b34a1f'},
  ];
  return (
    <>
      <Heading label={views.heading} />
      <div style={{display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 40}}>
        {sides.map((side, i) => (
          <div key={side.label} style={{...card, ...useEnter(10 + i * 24), overflow: 'hidden', minHeight: 430}}>
            <div style={{background: side.background, color: side.color, fontSize: 44, fontWeight: 900, padding: '22px 40px'}}>{side.label}</div>
            <div style={{padding: '36px 40px 10px'}}><Points points={side.items} delay={18 + i * 24} size={56} /></div>
          </div>
        ))}
      </div>
      <div style={{marginTop: 18}}><Source text={views.source} /></div>
    </>
  );
};

const TaiwanScene: React.FC<{props: FocusProps}> = ({props}) => (
  <>
    <Heading label={props.taiwan.heading} />
    <div style={{display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) 510px', gap: 56, alignItems: 'start'}}>
      <div><Points points={props.taiwan.points} size={58} /></div>
      <Impacts impacts={props.taiwan.impacts} delay={26} changeLabel="" />
    </div>
  </>
);

// 三則快訊同一個畫面，講到哪一則就亮哪一則。
const BriefsScene: React.FC<{props: FocusProps; active: number}> = ({props, active}) => (
  <>
    <div style={{display: 'flex', alignItems: 'baseline', gap: 24, marginBottom: 40}}>
      <span style={{width: 10, height: 52, borderRadius: 5, background: C.blue, alignSelf: 'center'}} />
      <span style={{fontSize: 58, fontWeight: 800}}>其他三則快訊</span>
    </div>
    {props.briefs.map((brief, i) => (
      <div key={i} style={{...card, display: 'grid', gridTemplateColumns: '92px 1fr', alignItems: 'center', padding: '20px 36px', marginBottom: 24, height: 172,
        opacity: i === active ? 1 : 0.42, borderColor: i === active ? C.blue : C.line}}>
        <span style={{fontSize: 68, fontWeight: 900, color: i === active ? C.blue : C.muted}}>{i + 1}</span>
        <div>
          <div style={{fontSize: 52, fontWeight: 900, lineHeight: 1.25}}>{brief.heading}</div>
          <div style={{fontSize: 38, fontWeight: 600, color: C.muted, marginTop: 6}}><Colored text={brief.point} /><span style={{fontSize: 28, marginLeft: 22}}>來源：{brief.source}</span></div>
        </div>
      </div>
    ))}
  </>
);

const TonightScene: React.FC<{props: FocusProps}> = ({props}) => (
  <>
    <Heading label="今晚看什麼" />
    <Points points={props.tonight.points} size={60} />
    <div style={{...card, ...useEnter(40), padding: '36px 48px', marginTop: 40, borderColor: C.blue}}>
      <div style={{fontSize: 36, fontWeight: 800, color: C.blue, marginBottom: 12}}>今天的結論</div>
      <div style={{fontSize: 60, fontWeight: 900, lineHeight: 1.35, textWrap: 'balance'}}><Colored text={props.tonight.takeaway} /></div>
    </div>
  </>
);

const OutroScene: React.FC<{greeting?: string}> = ({greeting}) => (
  <div style={{display: 'flex', flexDirection: 'column', justifyContent: 'center', height: '100%'}}>
    <div style={{...useEnter(0), fontSize: 40, color: C.blue, fontWeight: 800, letterSpacing: 6}}>感謝收看</div>
    {greeting && <div style={{...useEnter(0), marginTop: 28}}><Greeting text={greeting} size={56} /></div>}
    <div style={{...useEnter(8), fontSize: 96, fontWeight: 900, lineHeight: 1.25, margin: '28px 0'}}>免費提供即時資訊，<br />按讚加訂閱支持一下！</div>
    <div style={{...useEnter(16), fontSize: 40, color: C.muted}}>行情每小時更新 · usstock24.net</div>
  </div>
);

const Body: React.FC<{scene: Scene; props: FocusProps}> = ({scene, props}) => {
  switch (scene.key) {
    case 'hook': return <HookScene props={props} />;
    case 'indices': return <MarketScene props={props} />;
    case 'what': return <WhatScene props={props} />;
    case 'why': return <WhyScene props={props} />;
    case 'views': return <ViewsScene props={props} />;
    case 'taiwan': return <TaiwanScene props={props} />;
    case 'tonight': return <TonightScene props={props} />;
    case 'outro': return <OutroScene greeting={props.greeting} />;
    default: return <BriefsScene props={props} active={Number(scene.key.replace('brief', ''))} />;
  }
};

export const Focus: React.FC<FocusProps> = (props) => {
  setRedUp(props.redUp);
  const frame = useCurrentFrame();
  const total = props.scenes.reduce((sum, s) => sum + s.frames, 0);
  let start = 0;
  return (
    <AbsoluteFill style={{background: BACKGROUND, color: C.ink, fontFamily: FONT}}>
      <div style={{position: 'absolute', top: 44, left: 100, right: 100, display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 30}}>
        <span style={{fontWeight: 800, display: 'flex', alignItems: 'center', gap: 12}}><Logo size={42} shadow={false} />美股觀測站 <span style={{color: C.blue}}>24H</span></span>
        <span style={{color: C.muted}}>{props.dateLabel}</span>
      </div>
      <div style={{position: 'absolute', top: 100, left: 100, right: 100, height: 6, background: C.line, borderRadius: 3}}>
        <div style={{width: `${frame / total * 100}%`, height: '100%', background: 'linear-gradient(90deg, #ffc178, #ff8a5c)', borderRadius: 3}} />
      </div>
      {props.scenes.map((scene) => {
        const from = start;
        start += scene.frames;
        return (
          <Sequence key={scene.key} from={from} durationInFrames={scene.frames} layout="none">
            <div style={{position: 'absolute', top: 160, left: 100, right: 100, bottom: 170}}><Body scene={scene} props={props} /></div>
            <Captions captions={scene.captions} />
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};

// YouTube 縮圖（1280×720）：主角漲跌幅與一個問句，走勢圖放在下方、不和文字重疊。右下角留給 YouTube 的影片長度。
export const FocusThumb: React.FC<FocusProps> = (props) => {
  setRedUp(props.redUp);
  const {hero, question} = props;
  const color = tint(hero.change);
  const w = 1280, h = 170;
  const lo = Math.min(...hero.history), hi = Math.max(...hero.history);
  const line = hero.history.map((v, i) => `${i ? 'L' : 'M'}${(i / (hero.history.length - 1) * w).toFixed(1)},${(h - 24 - (v - lo) / (hi - lo || 1) * (h - 34)).toFixed(1)}`).join(' ');
  return (
    <AbsoluteFill style={{background: BACKGROUND, color: C.ink, fontFamily: FONT}}>
      {hero.history.length > 1 && (
        <svg width={w} height={h} style={{position: 'absolute', left: 0, bottom: 0}}>
          <path d={`${line} L${w},${h} L0,${h} Z`} fill={color} opacity={0.12} />
          <path d={line} fill="none" stroke={color} strokeWidth={5} opacity={0.6} strokeLinejoin="round" />
        </svg>
      )}
      <div style={{position: 'absolute', top: 44, left: 72, right: 72, display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 32, fontWeight: 800}}>
        <span style={{display: 'flex', alignItems: 'center', gap: 14}}><Logo size={48} shadow={false} />美股觀測站 <span style={{color: C.blue}}>24H</span></span>
        <span style={{fontWeight: 600, color: C.muted}}>{props.dateLabel}</span>
      </div>
      <div style={{position: 'absolute', top: 158, left: 72, right: 72, whiteSpace: 'nowrap'}}>
        <div style={{display: 'flex', alignItems: 'center', gap: 24, fontSize: 80, fontWeight: 800, lineHeight: 1.2}}>
          <span>{hero.name}</span><span style={{fontWeight: 900, color}}><Pct v={hero.change} /></span>
        </div>
        <div style={{fontSize: fit(question, 1130, 112), fontWeight: 900, lineHeight: 1.22, marginTop: 14}}>
          {question.map((text, i) => <div key={i}>{text}</div>)}
        </div>
      </div>
    </AbsoluteFill>
  );
};

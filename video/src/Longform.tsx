import React from 'react';
import {AbsoluteFill, Easing, interpolate, Sequence, useCurrentFrame} from 'remotion';
import {Greeting, Logo} from './Brand';
import {Arrow, Pct, setRedUp, tint} from './trend';

// 橫式長影片（1920×1080）：每日美股收盤總整理。配色與網站、Shorts 相同。
export const C = {bg: '#f6fbff', panel: '#ffffff', line: '#dceaf5', ink: '#23384a', muted: '#5f7689', blue: '#e8703f'};
export const SHADOW = '0 8px 24px rgba(74,143,209,0.12)';
export const FONT = '"PingFang TC", "Heiti TC", "Microsoft JhengHei", "Noto Sans CJK TC", "Noto Sans TC", system-ui, sans-serif';

export type Caption = {text: string; from: number; to: number};
type Scene = {key: string; frames: number; captions: Caption[]};
export type Impact = {name: string; direction: 'up' | 'down' | 'unknown'; change?: number; price?: number; label?: string}; // change＝實際漲跌幅，沒有行情就不顯示；price＝收盤價（台股），label＝漲跌的期間
type Section = {heading: string; source: string; points: string[]; impacts?: Impact[]};
export type IndexSeries = {name: string; close: number; change: number; history: number[]; dates: string[]};
export type Mover = {code: string; name: string; price: number; change: number};
// 本週重點行事曆：一天一張卡，事件依台灣時間排列。forecast／previous 只有經濟數據才有。
type CalendarEvent = {kind: '數據' | '聯準會' | '財報' | '台灣' | '休市'; title: string; time?: string; forecast?: string; previous?: string; star?: boolean};
type CalendarDay = {date: string; weekday: string; events: CalendarEvent[]};
export type WeekCalendar = {range: string; note?: string; days: CalendarDay[]};
export type LongformProps = {
  dateLabel: string;
  title: string;
  marketLabel: string;
  series?: string; // 美股收盤總整理／美股一週回顧／美股本週展望
  moversLabel?: string;
  changeLabel?: string; // 「可能影響」裡實際漲跌幅的期間：昨／上週
  indices: IndexSeries[];
  movers: Mover[];
  news: Section[];
  taiwan: Section;
  calendar?: WeekCalendar; // 一週回顧才有
  closing?: string; // 總結那段的文字
  scenes: Scene[];
  greeting?: string; // 特殊節日的祝福，顯示在結尾
  redUp?: boolean; // 紅漲綠跌（見 trend.tsx）
};


export const useEnter = (delay = 0) => {
  const frame = useCurrentFrame();
  const p = interpolate(frame - delay, [0, 16], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic),
  });
  return {opacity: p, transform: `translateY(${(1 - p) * 30}px)`};
};

export const Heading: React.FC<{label: string; sub?: string}> = ({label, sub}) => {
  const style = useEnter(0);
  return (
    <div style={{...style, display: 'flex', alignItems: 'baseline', gap: 24, marginBottom: 44}}>
      <span style={{width: 10, height: 52, borderRadius: 5, background: C.blue, alignSelf: 'center'}} />
      <span style={{fontSize: 58, fontWeight: 800}}>{label}</span>
      {sub && <span style={{fontSize: 30, color: C.muted}}>{sub}</span>}
    </div>
  );
};

// 指數走勢小圖：近 2 個月收盤，畫出的長度隨時間展開。
export const Spark: React.FC<{series: IndexSeries; delay: number}> = ({series, delay}) => {
  const frame = useCurrentFrame();
  const w = 360, h = 130;
  const lo = Math.min(...series.history), hi = Math.max(...series.history);
  const pts = series.history.map((v, i) => [i / (series.history.length - 1) * w, h - (v - lo) / (hi - lo || 1) * h]);
  const shown = interpolate(frame - delay, [0, 40], [2, pts.length], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const path = pts.slice(0, Math.max(2, Math.floor(shown))).map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');
  return (
    <svg width={w} height={h + 8} style={{overflow: 'visible'}}>
      <path d={path} fill="none" stroke={tint(series.change)} strokeWidth={5} strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
};

const IndicesScene: React.FC<{props: LongformProps}> = ({props}) => (
  <>
    <Heading label="美股四大指數" sub={props.marketLabel} />
    <div style={{display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 32}}>
      {props.indices.map((s, i) => {
        const style = useEnter(8 + i * 6);
        return (
          <div key={s.name} style={{...style, background: C.panel, border: `2px solid ${C.line}`, borderRadius: 24, boxShadow: SHADOW,
            padding: '30px 38px', display: 'flex', justifyContent: 'space-between', alignItems: 'center'}}>
            <div>
              <div style={{fontSize: 40, fontWeight: 800}}>{s.name}</div>
              <div style={{fontSize: 34, color: C.muted, marginTop: 8}}>{s.close.toLocaleString('en-US')}</div>
              <div style={{fontSize: 56, fontWeight: 800, color: tint(s.change), marginTop: 6}}><Pct v={s.change} /></div>
            </div>
            <div style={{textAlign: 'right'}}>
              <Spark series={s} delay={14 + i * 6} />
              <div style={{fontSize: 22, color: C.muted, marginTop: 6}}>近 2 個月收盤走勢</div>
            </div>
          </div>
        );
      })}
    </div>
  </>
);

const StocksScene: React.FC<{props: LongformProps}> = ({props}) => {
  const max = Math.max(...props.movers.map((m) => Math.abs(m.change)), 1);
  return (
    <>
      <Heading label="大型股漲跌" sub={`${props.moversLabel ?? '當日漲跌幅最大'} · 股價為美元收盤價`} />
      {props.movers.map((m, i) => {
        const style = useEnter(8 + i * 4);
        return (
          <div key={m.code} style={{...style, display: 'grid', gridTemplateColumns: '300px 1fr 200px 210px', alignItems: 'center',
            gap: 28, marginBottom: 20}}>
            <div style={{fontSize: 38, fontWeight: 800}}>{m.name}</div>
            <div style={{height: 40, display: 'flex', justifyContent: m.change >= 0 ? 'flex-start' : 'flex-end',
              background: '#e6eff7', borderRadius: 999}}>
              <div style={{width: `${Math.abs(m.change) / max * 100}%`, background: tint(m.change), borderRadius: 999, opacity: 0.85}} />
            </div>
            <div style={{fontSize: 40, fontWeight: 800, color: tint(m.change), textAlign: 'right'}}><Pct v={m.change} /></div>
            <div style={{fontSize: 40, fontWeight: 800, color: tint(m.change), textAlign: 'right', whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums'}}>
              {m.price.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2})}
            </div>
          </div>
        );
      })}
    </>
  );
};

// 這則新聞可能影響的個股或大盤：左邊外框標籤是推估（▲ 可能漲／▼ 可能跌），右邊是已經發生的漲跌幅（昨／上週），看不準的標灰色「受影響」。
const INDEX_EN: Record<string, string> = {'標普 500': 'S&P 500', '那斯達克': 'Nasdaq', '道瓊': 'Dow Jones', '費城半導體': 'SOX'};
// title：收盤後才做的影片改列實際收盤（例如「今天收盤」），不標可能漲跌
export const Impacts: React.FC<{impacts: Impact[]; delay: number; changeLabel: string; title?: string}> = ({impacts, delay, changeLabel, title}) => (
  <div style={{...useEnter(delay), background: '#fff', border: `3px solid ${C.line}`, borderRadius: 28, padding: '22px 34px 20px'}}>
    <div style={{fontSize: 38, fontWeight: 800, color: C.blue, marginBottom: 8}}>{title ?? '可能影響'}</div>
    {impacts.map(({name, direction, change, price, label}, i) => {
      const value = direction === 'up' ? 1 : direction === 'down' ? -1 : 0;
      return (
        <div key={name} style={{padding: '11px 0', borderTop: i ? `2px solid ${C.line}` : 'none'}}>
          <div style={{fontSize: 46, fontWeight: 800, lineHeight: 1.25, whiteSpace: 'nowrap', display: 'flex', alignItems: 'baseline', height: 58}}>
            {/* 有股價時名稱最多用 236px，名稱長就縮小 */}
            <span style={price === undefined ? {} : {fontSize: Math.min(46, Math.floor(236 / name.length))}}>{name}</span>
            {INDEX_EN[name] && <span style={{fontSize: 30, fontWeight: 700, color: C.muted, marginLeft: 12}}>{INDEX_EN[name]}</span>}
            {price !== undefined && (
              <span style={{fontSize: 38, color: tint(change ?? 0), marginLeft: 'auto', fontVariantNumeric: 'tabular-nums'}}>{price.toLocaleString('en-US', {maximumFractionDigits: 2})}</span>
            )}
          </div>
          <div style={{display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 20, marginTop: 6, whiteSpace: 'nowrap'}}>
            {!title && <span style={{color: value ? tint(value) : C.muted, border: `3px solid ${value ? tint(value) : C.muted}`, borderRadius: 999, padding: '4px 20px', display: 'inline-flex', alignItems: 'center', gap: 10, fontSize: 34, fontWeight: 800}}>
              {value !== 0 && <Arrow up={value > 0} />}{value > 0 ? '可能漲' : value < 0 ? '可能跌' : '受影響'}
            </span>}
            {change !== undefined && (
              <span style={{fontSize: 38, fontWeight: 800, color: tint(change), marginLeft: 'auto'}}>
                <span style={{fontSize: 30, fontWeight: 700, color: C.muted, marginRight: 12}}>{label ?? changeLabel}</span><Pct v={change} />
              </span>
            )}
          </div>
        </div>
      );
    })}
    {!title && <div style={{fontSize: 26, color: C.muted, marginTop: 8}}>可能漲跌依新聞推估，僅供參考</div>}
  </div>
);

const PointsScene: React.FC<{section: Section; label: string; changeLabel?: string}> = ({section, label, changeLabel = '昨'}) => {
  const sub = useEnter(6);
  const outlook = section.heading === label; // 看點段的標題已放在最上面，不重複顯示
  const impacts = section.impacts ?? [];
  return (
    <>
      <Heading label={label} />
      {/* 有「可能影響」時放在右側，重點文字排左邊 */}
      <div style={{display: 'grid', gridTemplateColumns: impacts.length ? 'minmax(0, 1fr) 510px' : '1fr', gap: 50, alignItems: 'start'}}>
        <div>
          {!outlook && <div style={{...sub, fontSize: 76, fontWeight: 800, lineHeight: 1.25, marginBottom: 48}}>{section.heading}</div>}
          {section.points.map((point, i) => {
            const style = useEnter(14 + i * 8);
            return (
              <div key={i} style={{...style, display: 'flex', gap: 26, fontSize: outlook ? 58 : 48, fontWeight: 700,
                lineHeight: impacts.length ? 1.32 : 1.45, marginBottom: outlook ? 44 : 26}}>
                <span style={{color: C.blue}}>●</span><span>{point}</span>
              </div>
            );
          })}
          <div style={{...useEnter(30), fontSize: 30, color: C.muted, marginTop: impacts.length ? 0 : 20}}>來源：{section.source}</div>
        </div>
        {impacts.length > 0 && <Impacts impacts={impacts} delay={14 + section.points.length * 8} changeLabel={changeLabel} />}
      </div>
    </>
  );
};

// 標題用空格隔開各個內容。每個內容整段留在同一行，只在內容之間換行；太長放不下時縮小字級。
const TITLE_WIDTH = 1600;
const titlePhrases = (title: string) => title.trim().split(/\s+/).reduce<string[]>((out, word) => {
  // 「S&P 500」「AI PC」這類英數字之間的空格不算分隔
  const last = out[out.length - 1];
  if (last && /[A-Za-z0-9&]$/.test(last) && /^[A-Za-z0-9]/.test(word)) out[out.length - 1] = `${last} ${word}`;
  else out.push(word);
  return out;
}, []);
const titleSize = (phrases: string[], max: number) => {
  const units = Math.max(1, ...phrases.map((p) => [...p].reduce((n, ch) => n + (ch.charCodeAt(0) < 256 ? 0.7 : 1), 0)));
  return Math.min(max, Math.floor(TITLE_WIDTH / units));
};

const TitleScene: React.FC<{props: LongformProps; closing?: boolean}> = ({props, closing}) => {
  const a = useEnter(0), b = useEnter(8), c = useEnter(16);
  const phrases = closing ? ['免費提供即時資訊，', '按讚加訂閱支持一下！'] : titlePhrases(props.title);
  return (
    <div style={{display: 'flex', flexDirection: 'column', justifyContent: 'center', height: '100%'}}>
      <div style={{...a, fontSize: 40, color: C.blue, fontWeight: 800, letterSpacing: 6}}>
        {closing ? '感謝收看' : (props.series ?? '美股收盤總整理')}
      </div>
      {closing && props.greeting && <div style={{...a, marginTop: 28}}><Greeting text={props.greeting} size={56} /></div>}
      <div style={{...b, fontSize: titleSize(phrases, closing ? 96 : 104), fontWeight: 900, lineHeight: 1.2, margin: '28px 0', maxWidth: TITLE_WIDTH, textWrap: 'balance'}}>
        {phrases.map((phrase, i) => (
          <React.Fragment key={i}>{i > 0 && ' '}<span style={{display: 'inline-block', whiteSpace: 'nowrap'}}>{phrase}</span></React.Fragment>
        ))}
      </div>
      <div style={{...c, fontSize: 40, color: C.muted}}>
        {closing ? '行情每小時更新 · usstock24.net' : `${props.dateLabel} · 台灣時間早上 7:30`}
      </div>
    </div>
  );
};

const KIND_STYLE: Record<CalendarEvent['kind'], {background: string; color: string}> = {
  數據: {background: '#dcefff', color: '#1f5f96'},
  聯準會: {background: '#e9e3fb', color: '#5a43a3'},
  財報: {background: '#ffe6d8', color: '#b34a1f'},
  台灣: {background: '#dbf3ea', color: '#0c6b4d'},
  休市: {background: '#e8edf2', color: '#4f6577'},
};

const CalendarScene: React.FC<{calendar: WeekCalendar}> = ({calendar}) => {
  const rows = calendar.days.reduce((n, d) => n + d.events.length, 0);
  // 事件多的週次縮小行高與字級，整週仍放得進一個畫面
  const row = Math.min(68, Math.floor((600 - calendar.days.length * 30) / Math.max(1, rows)));
  const size = Math.min(40, Math.floor(row * 0.64));
  const columns = '120px 116px 1fr 250px 250px';
  return (
    <>
      <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'baseline'}}>
        <Heading label="本週重點行事曆" sub={`${calendar.range} · 台灣時間`} />
        {calendar.note && <span style={{fontSize: 30, color: C.muted, whiteSpace: 'nowrap'}}>{calendar.note}</span>}
      </div>
      {calendar.days.map((day, i) => {
        const style = useEnter(8 + i * 6);
        return (
          <div key={day.date} style={{...style, display: 'grid', gridTemplateColumns: '236px 1fr', background: C.panel,
            border: `2px solid ${C.line}`, borderRadius: 18, boxShadow: SHADOW, marginBottom: 14, overflow: 'hidden'}}>
            <div style={{display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 12, background: '#fff0e7', whiteSpace: 'nowrap'}}>
              <span style={{fontSize: 40, fontWeight: 900}}>{day.date}</span>
              <span style={{fontSize: 30, fontWeight: 800, color: C.blue}}>{day.weekday}</span>
            </div>
            <div style={{padding: '6px 28px'}}>
              {day.events.map((event, j) => (
                <div key={j} style={{display: 'grid', gridTemplateColumns: columns, alignItems: 'center', gap: 18, height: row,
                  fontSize: size, whiteSpace: 'nowrap'}}>
                  <span style={{color: C.muted, fontWeight: 700, fontSize: size * 0.88}}>{event.time ?? ''}</span>
                  <span style={{...KIND_STYLE[event.kind], borderRadius: 999, textAlign: 'center', fontSize: size * 0.68, fontWeight: 800, padding: '3px 0'}}>{event.kind}</span>
                  <span style={{fontWeight: 800, gridColumn: event.forecast || event.previous ? undefined : '3 / -1'}}>
                    {event.title}{event.star && <span style={{color: C.blue}}> ★</span>}
                  </span>
                  {(event.forecast || event.previous) && (
                    <>
                      <span><span style={{color: C.muted, fontSize: size * 0.72}}>預估 </span><b>{event.forecast ?? '－'}</b></span>
                      <span><span style={{color: C.muted, fontSize: size * 0.72}}>前值 </span><b>{event.previous ?? '－'}</b></span>
                    </>
                  )}
                </div>
              ))}
            </div>
          </div>
        );
      })}
    </>
  );
};

const SummaryScene: React.FC<{text: string}> = ({text}) => {
  const body = useEnter(8);
  return (
    <>
      <Heading label="今日總結" />
      <div style={{...body, fontSize: 60, fontWeight: 700, lineHeight: 1.5, maxWidth: 1600}}>{text}</div>
    </>
  );
};

const SceneBody: React.FC<{scene: Scene; props: LongformProps}> = ({scene, props}) => {
  if (scene.key === 'intro') return <TitleScene props={props} />;
  if (scene.key === 'outro') return <TitleScene props={props} closing />;
  if (scene.key === 'closing') return <SummaryScene text={props.closing ?? ''} />;
  if (scene.key === 'indices') return <IndicesScene props={props} />;
  if (scene.key === 'stocks') return <StocksScene props={props} />;
  if (scene.key === 'taiwan') return <PointsScene section={props.taiwan} label={props.taiwan.heading} />;
  if (scene.key === 'calendar') return props.calendar ? <CalendarScene calendar={props.calendar} /> : null;
  const index = Number(scene.key.replace('news', ''));
  return <PointsScene section={props.news[index]} label={`重點新聞 ${index + 1}／${props.news.length}`} changeLabel={props.changeLabel} />;
};

export const Captions: React.FC<{captions: Caption[]}> = ({captions}) => {
  const frame = useCurrentFrame();
  const current = captions.find((c) => frame >= c.from && frame < c.to);
  if (!current) return null;
  return (
    <div style={{position: 'absolute', left: 0, right: 0, bottom: 56, display: 'flex', justifyContent: 'center'}}>
      <div style={{background: 'rgba(35,56,74,.9)', color: '#fff', padding: '14px 36px', borderRadius: 14, fontSize: 44, fontWeight: 700}}>
        {current.text}
      </div>
    </div>
  );
};

export const Longform: React.FC<LongformProps> = (props) => {
  setRedUp(props.redUp);
  const frame = useCurrentFrame();
  let start = 0;
  const total = props.scenes.reduce((sum, s) => sum + s.frames, 0);
  return (
    <AbsoluteFill style={{background: `radial-gradient(ellipse at 82% 0%, #dcefff 0%, transparent 58%), radial-gradient(ellipse at 8% 100%, #ffe9dc 0%, transparent 55%), ${C.bg}`,
      color: C.ink, fontFamily: FONT}}>
      <div style={{position: 'absolute', top: 44, left: 100, right: 100, display: 'flex', justifyContent: 'space-between',
        alignItems: 'center', fontSize: 30}}>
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
            <div style={{position: 'absolute', top: 160, left: 100, right: 100, bottom: 170}}>
              <SceneBody scene={scene} props={props} />
            </div>
            <Captions captions={scene.captions} />
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};

const demoHistory = Array.from({length: 44}, (_, i) => 100 + Math.sin(i / 5) * 4 + i * 0.2);
export const longformSample: LongformProps = {
  dateLabel: '2026 年 12 月 11 日 星期五',
  title: '聯準會升息 科技股重挫 美光逆勢大漲',
  marketLabel: '2026/12/10 美東收盤',
  indices: ['標普 500', '那斯達克', '道瓊', '費城半導體'].map((name, i) => ({
    name, close: 7500 + i * 1000, change: [-0.5, -1.2, 0.3, 2.1][i], history: demoHistory, dates: [],
  })),
  movers: [
    {code: 'MU', name: '美光', price: 739.08, change: 11.11},
    {code: 'TSLA', name: '特斯拉', price: 349.02, change: -4.3},
    {code: 'AMD', name: '超微', price: 437.85, change: 4.51},
    {code: 'MSFT', name: '微軟', price: 457.89, change: -3.98},
  ],
  news: [{heading: '聯準會升息一碼', source: 'CNBC', points: ['華許暗示還會再升息', 'AI 生產力有助壓低通膨'],
    impacts: [{name: '那斯達克', direction: 'down'}, {name: '標普 500', direction: 'unknown'}]}],
  taiwan: {heading: '今天美股及台股看什麼', source: '綜合整理', points: ['台積電 ADR 上漲 1.12%', '美光大漲帶動記憶體族群']},
  scenes: [
    {key: 'intro', frames: 150, captions: [{text: '早安，這裡是美股觀測站。', from: 0, to: 150}]},
    {key: 'indices', frames: 240, captions: []},
    {key: 'stocks', frames: 240, captions: []},
    {key: 'news0', frames: 240, captions: []},
    {key: 'taiwan', frames: 240, captions: []},
    {key: 'closing', frames: 150, captions: []},
  ],
};

// YouTube 縮圖（1280×720）：日期、標題與四大指數漲跌。
export const LongThumb: React.FC<LongformProps> = (props) => (setRedUp(props.redUp), (
  <AbsoluteFill style={{background: `radial-gradient(ellipse at 82% 0%, #dcefff 0%, transparent 58%), radial-gradient(ellipse at 8% 100%, #ffe9dc 0%, transparent 55%), ${C.bg}`,
    color: C.ink, fontFamily: FONT, padding: '56px 64px', display: 'flex', flexDirection: 'column'}}>
    <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 34, fontWeight: 800}}>
      <span style={{display: 'flex', alignItems: 'center', gap: 14}}><Logo size={50} shadow={false} />美股觀測站 <span style={{color: C.blue}}>24H</span></span>
      <span style={{background: 'linear-gradient(135deg, #ffc178, #ff8a5c)', color: '#3a1d10', padding: '8px 24px', borderRadius: 999}}>{props.series ?? '美股收盤總整理'}</span>
    </div>
    <div style={{fontSize: 36, color: C.muted, marginTop: 34}}>{props.dateLabel}</div>
    <div style={{fontSize: 84, fontWeight: 900, lineHeight: 1.18, marginTop: 14, flex: 1, textWrap: 'balance', wordBreak: 'keep-all', overflowWrap: 'anywhere'}}>{props.title}</div>
    <div style={{display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 18}}>
      {props.indices.map((s) => (
        <div key={s.name} style={{background: C.panel, border: `2px solid ${C.line}`, borderRadius: 18, padding: '16px 20px', boxShadow: SHADOW}}>
          <div style={{fontSize: 28, fontWeight: 800}}>{s.name}</div>
          <div style={{fontSize: 44, fontWeight: 900, color: tint(s.change)}}><Pct v={s.change} /></div>
        </div>
      ))}
    </div>
  </AbsoluteFill>
));

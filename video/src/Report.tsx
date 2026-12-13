import React from 'react';
import {AbsoluteFill, Easing, interpolate, Sequence, useCurrentFrame, useVideoConfig} from 'remotion';

// 與網站相同的配色。
const C = {
  bg: '#0a101b',
  panel: '#101927',
  line: '#233147',
  ink: '#eff5ff',
  muted: '#a3b3ca',
  blue: '#79aaff',
  up: '#50dfb5',
  down: '#fb8295',
};
const FONT = '"PingFang TC", "Heiti TC", "Microsoft JhengHei", "Noto Sans CJK TC", "Noto Sans TC", system-ui, sans-serif';

export type SceneKey = 'intro' | 'market' | 'news' | 'watch';
export type Caption = {text: string; from: number; to: number}; // 以該段開頭起算的影格
export type Scene = {key: SceneKey; frames: number; captions: Caption[]};
export type ReportProps = {
  slotLabel: string; // 例如 12/04 19:00
  series?: string; // 時段名稱或單元，例如「個股焦點」
  dateLabel: string; // 例如 2026 年 12 月 4 日 星期五
  title: string;
  market: string;
  news: string;
  source: string;
  tone: string;
  watch: string;
  screenPoints?: string[]; // 重點版：新聞畫面改列出旁白講到的每則新聞重點
  watchPoints?: string[]; // 重點版：觀察重點畫面列出旁白講到的每個事件
  scenes: Scene[];
};

const LABELS: Record<SceneKey, string> = {
  intro: '整點快報',
  market: '盤勢追蹤',
  news: '市場新聞',
  watch: '觀察重點',
};

// 字多時自動縮小，避免文字壓到下方字幕。
const fit = (text: string, base: number) => (text.length <= 70 ? base : text.length <= 110 ? base * 0.94 : text.length <= 170 ? base * 0.85 : base * 0.74);

const toneColor = (tone: string) => (tone === '偏多' ? C.up : tone === '偏空' ? C.down : C.blue);

// 把文中的數字上色：前面是「跌」或負號用下跌色，「漲」或正號用上漲色，其他用藍色。
const Highlight: React.FC<{text: string}> = ({text}) => {
  const parts = text.split(/([+\-−]?\d[\d,.]*\s?%?)/);
  return (
    <>
      {parts.map((part, i) => {
        // 只標示漲跌幅與價格（含 % 或小數點），「標普 500」這類名稱不上色。
        if (i % 2 === 0 || !/[%.]/.test(part)) return <React.Fragment key={i}>{part}</React.Fragment>;
        const before = parts[i - 1].slice(-3);
        const color = /跌|挫|瀉|殺|崩|下滑|走低/.test(before) || /^[-−]/.test(part)
          ? C.down
          : /漲|飆|噴|揚|上升|走高/.test(before) || /^\+/.test(part)
            ? C.up
            : C.blue;
        return <span key={i} style={{color, fontWeight: 800}}>{part}</span>;
      })}
    </>
  );
};

// 每段開頭的淡入與上移。
const useEnter = (delay = 0) => {
  const frame = useCurrentFrame();
  const progress = interpolate(frame - delay, [0, 14], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });
  return {opacity: progress, transform: `translateY(${(1 - progress) * 40}px)`};
};

const ToneBadge: React.FC<{tone: string}> = ({tone}) => (
  <span style={{
    display: 'inline-block', padding: '10px 26px', borderRadius: 14, fontSize: 40, fontWeight: 800,
    color: toneColor(tone), background: '#16233a', border: `3px solid ${toneColor(tone)}`,
  }}>
    市場氣氛：{tone}
  </span>
);

// 重點版的條列：不編號，每條之間用分隔線隔開。
const PointList: React.FC<{points: string[]; first: React.CSSProperties; rest: React.CSSProperties}> = ({points, first, rest}) => (
  <>
    {points.map((point, i) => (
      <div key={i} style={{...(i === 0 ? first : rest), fontSize: 54, fontWeight: 700, lineHeight: 1.45,
        padding: '30px 0', borderTop: i === 0 ? 'none' : `3px solid ${C.line}`, paddingTop: i === 0 ? 0 : 30}}>
        <Highlight text={point} />
      </div>
    ))}
  </>
);

const SceneBody: React.FC<{scene: SceneKey; props: ReportProps}> = ({scene, props}) => {
  const label = useEnter(0);
  const body = useEnter(6);
  const extra = useEnter(14);
  return (
    <div style={{padding: '0 80px'}}>
      <div style={{...label, display: 'flex', alignItems: 'center', gap: 20, marginBottom: 48}}>
        <span style={{width: 12, height: 56, borderRadius: 6, background: C.blue}} />
        <span style={{fontSize: 52, fontWeight: 800, color: C.blue, letterSpacing: 4}}>{LABELS[scene]}</span>
      </div>
      {scene === 'intro' && (
        <>
          {/* 標題放最前面、最大：開場第一眼就看到重點，也是網站上的封面 */}
          <div style={{...body, fontSize: 112, fontWeight: 900, lineHeight: 1.22, textWrap: 'balance', wordBreak: 'keep-all', overflowWrap: 'anywhere'}}><Highlight text={props.title} /></div>
          <div style={{...extra, display: 'flex', alignItems: 'baseline', gap: 28, marginTop: 72}}>
            <span style={{fontSize: 96, fontWeight: 800, letterSpacing: -2}}>{props.slotLabel.split(' ')[1]}</span>
            <span style={{fontSize: 48, fontWeight: 800, color: C.blue}}>{props.series ?? '市場快報'}</span>
          </div>
          <div style={{...extra, fontSize: 40, color: C.muted, marginTop: 16}}>{props.dateLabel} · 台灣時間</div>
          <div style={{...extra, marginTop: 48}}><ToneBadge tone={props.tone} /></div>
        </>
      )}
      {scene === 'market' && (
        <div style={{...body, fontSize: fit(props.market, 66), fontWeight: 700, lineHeight: 1.55}}><Highlight text={props.market} /></div>
      )}
      {scene === 'news' && (props.screenPoints?.length ?? 0) > 0 && (
        <>
          <PointList points={props.screenPoints!} first={body} rest={extra} />
          <div style={{...extra, fontSize: 38, color: C.muted, marginTop: 48}}>來源：{props.source}</div>
        </>
      )}
      {scene === 'news' && !(props.screenPoints?.length) && (
        <>
          <div style={{...body, fontSize: fit(props.news, 60), fontWeight: 700, lineHeight: 1.55}}><Highlight text={props.news} /></div>
          <div style={{...extra, fontSize: 38, color: C.muted, marginTop: 48}}>來源：{props.source}</div>
        </>
      )}
      {scene === 'watch' && (
        <>
          <div style={{...body, marginBottom: 48}}><ToneBadge tone={props.tone} /></div>
          {(props.watchPoints?.length ?? 0) > 0
            ? <PointList points={props.watchPoints!} first={extra} rest={extra} />
            : <div style={{...extra, fontSize: fit(props.watch, 62), fontWeight: 700, lineHeight: 1.55}}><Highlight text={props.watch} /></div>}
        </>
      )}
    </div>
  );
};

const Captions: React.FC<{captions: Caption[]}> = ({captions}) => {
  const frame = useCurrentFrame();
  const current = captions.find((c) => frame >= c.from && frame < c.to) ?? captions[captions.length - 1];
  if (!current) return null;
  return (
    <div style={{
      position: 'absolute', left: 60, right: 60, bottom: 230, minHeight: 200, display: 'flex',
      alignItems: 'center', justifyContent: 'center', padding: '28px 40px', borderRadius: 24,
      background: 'rgba(5, 9, 16, 0.82)', border: `2px solid ${C.line}`,
    }}>
      <span style={{fontSize: 50, lineHeight: 1.45, fontWeight: 600, textAlign: 'center'}}>{current.text}</span>
    </div>
  );
};

const Progress: React.FC<{scenes: Scene[]}> = ({scenes}) => {
  const frame = useCurrentFrame();
  let start = 0;
  return (
    <div style={{display: 'flex', gap: 12, padding: '0 60px'}}>
      {scenes.map((scene) => {
        const filled = interpolate(frame, [start, start + scene.frames], [0, 100], {
          extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
        });
        start += scene.frames;
        return (
          <div key={scene.key} style={{flex: 1, height: 10, borderRadius: 5, background: C.line, overflow: 'hidden'}}>
            <div style={{width: `${filled}%`, height: '100%', background: C.blue}} />
          </div>
        );
      })}
    </div>
  );
};

export const Report: React.FC<ReportProps> = (props) => {
  const {fps} = useVideoConfig();
  let from = 0;
  return (
    <AbsoluteFill style={{
      fontFamily: FONT, color: C.ink,
      background: `radial-gradient(ellipse at 80% 0%, #1a2c4d 0%, transparent 55%), ${C.bg}`,
    }}>
      <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '90px 60px 36px'}}>
        <div style={{display: 'flex', alignItems: 'center', gap: 18, fontSize: 46, fontWeight: 800}}>
          <span style={{
            width: 72, height: 72, borderRadius: 18, background: C.blue, color: C.bg,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
          }}>↗</span>
          美股觀測站<span style={{color: C.blue, fontSize: 32, marginLeft: 4}}>24H</span>
        </div>
        <div style={{fontSize: 38, color: C.muted}}>台灣時間 {props.slotLabel}</div>
      </div>
      <Progress scenes={props.scenes} />
      <div style={{position: 'absolute', top: 330, left: 0, right: 0}}>
        {props.scenes.map((scene) => {
          const sequence = (
            <Sequence key={scene.key} from={from} durationInFrames={scene.frames} layout="none">
              <SceneBody scene={scene.key} props={props} />
            </Sequence>
          );
          from += scene.frames;
          return sequence;
        })}
      </div>
      {(() => {
        let start = 0;
        return props.scenes.map((scene) => {
          const sequence = (
            <Sequence key={scene.key} from={start} durationInFrames={scene.frames} layout="none">
              <Captions captions={scene.captions} />
            </Sequence>
          );
          start += scene.frames;
          return sequence;
        });
      })()}
      <div style={{position: 'absolute', bottom: 120, left: 0, right: 0, textAlign: 'center', fontSize: 30, color: C.muted}}>
        內容僅供參考，不構成投資建議 · 約 {Math.round(props.scenes.reduce((s, x) => s + x.frames, 0) / fps)} 秒
      </div>
    </AbsoluteFill>
  );
};

// Studio 預覽用的範例資料。
export const sampleProps: ReportProps = {
  slotLabel: '12/04 18:00',
  dateLabel: '2026 年 12 月 4 日 星期五',
  title: '就業數據前，美股期貨跌幅擴大',
  market: '前一交易日收盤 QQQ 漲 0.89%、SPY 漲 0.06%、DIA 跌 0.17%。',
  news: 'Test Wire 報導，那斯達克 100 期貨跌 2.3%，標普 500 期貨跌 1.1%，市場等待非農就業報告。',
  source: 'Test Wire · 12/04 17:30',
  tone: '偏空',
  watch: '市場焦點在今晚的非農就業報告，若數據高於預期，升息預期可能升溫，科技股壓力較大。',
  scenes: [
    {key: 'intro', frames: 150, captions: [{text: '台灣時間 18 點，美股快報。', from: 0, to: 150}]},
    {key: 'market', frames: 390, captions: [{text: '盤勢追蹤', from: 0, to: 390}]},
    {key: 'news', frames: 450, captions: [{text: '市場新聞', from: 0, to: 450}]},
    {key: 'watch', frames: 360, captions: [{text: '觀察重點', from: 0, to: 360}]},
  ],
};

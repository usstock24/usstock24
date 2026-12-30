import React from 'react';
import {Composition, Still} from 'remotion';
import {Avatar, Banner, FacebookCover, Favicon, Share} from './Brand';
import {Report, ReportProps, sampleProps} from './Report';
import {QuickShort, QuickShortProps} from './QuickShort';
import {Focus, FocusProps, FocusThumb} from './Focus';
import {CoverA, CoverB, CoverC, CoverD} from './Covers';
import {Longform, LongformProps, LongThumb, longformSample} from './Longform';

export const FPS = 30;

export const RemotionRoot: React.FC = () => (
  <>
  <Still id="Avatar" component={Avatar} width={800} height={800} />
  <Still id="Banner" component={Banner} defaultProps={{slogan: '每天帶你看懂美股'}} width={2560} height={1440} />
  <Still id="FacebookCover" component={FacebookCover} width={1640} height={624} />
  <Still id="Favicon" component={Favicon} width={192} height={192} />
  <Still id="Share" component={Share} width={1200} height={630} />
  <Still id="LongThumb" component={LongThumb} width={1280} height={720} defaultProps={longformSample} />
  <Composition
    id="Report"
    component={Report}
    width={1080}
    height={1920}
    fps={FPS}
    durationInFrames={45 * FPS}
    defaultProps={sampleProps}
    // 影片長度 = 四段旁白長度相加（由 scripts/make_video.py 依語音實際長度算好）。
    calculateMetadata={({props}: {props: ReportProps}) => ({
      durationInFrames: props.scenes.reduce((sum, scene) => sum + scene.frames, 0),
    })}
  />
  <Composition
    id="QuickShort"
    component={QuickShort}
    width={1080}
    height={1920}
    fps={FPS}
    durationInFrames={30 * FPS}
    defaultProps={{slotLabel: '', series: '', dataTime: '', scenes: []} as QuickShortProps}
    calculateMetadata={({props}: {props: QuickShortProps}) => ({
      durationInFrames: Math.max(1, props.scenes.reduce((sum, scene) => sum + scene.frames, 0)),
    })}
  />
  {[CoverA, CoverB, CoverC, CoverD].map((cover, i) => (
    <Still key={i} id={`Cover${'ABCD'[i]}`} component={cover as unknown as React.FC} width={1280} height={720} />
  ))}
  <Still id="FocusThumb" component={FocusThumb} width={1280} height={720} defaultProps={{hero: {history: []}, question: []} as unknown as FocusProps} />
  <Composition
    id="Focus"
    component={Focus}
    width={1920}
    height={1080}
    fps={FPS}
    durationInFrames={60 * FPS}
    defaultProps={{scenes: []} as unknown as FocusProps}
    calculateMetadata={({props}: {props: FocusProps}) => ({
      durationInFrames: Math.max(1, props.scenes.reduce((sum, scene) => sum + scene.frames, 0)),
    })}
  />
  <Composition
    id="Longform"
    component={Longform}
    width={1920}
    height={1080}
    fps={FPS}
    durationInFrames={60 * FPS}
    defaultProps={longformSample}
    // 每日橫式長影片：長度由 scripts/make_longform.py 依語音算好。
    calculateMetadata={({props}: {props: LongformProps}) => ({
      durationInFrames: props.scenes.reduce((sum, scene) => sum + scene.frames, 0),
    })}
  />
  </>
);

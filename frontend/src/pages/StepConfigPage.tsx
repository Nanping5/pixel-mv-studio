import React, { useState } from "react";
import { formatSec } from "../api";
import { ArrowLeftIcon, ArrowRightIcon, DownloadIcon, EditIcon } from "../components/Icons";
import type {
  AspectRatio,
  CustomThemeConfig,
  JobRecord,
  ShotPreset,
  SubtitleTheme,
  ThemeOption,
} from "../types";

interface StepConfigPageProps {
  job: JobRecord;
  titleInput: string;
  artistInput: string;
  bpmInput: string;
  lrcDraft: string;
  lrcSaving: boolean;
  lrcSaveMsg: string;
  selectedThemeId: string | null;
  shotCount: ShotPreset;
  aspectRatio: AspectRatio;
  subtitleTheme: SubtitleTheme;
  customTheme: CustomThemeConfig;
  submitting: boolean;
  errorMsg: string;
  onChangeTitle: (v: string) => void;
  onChangeArtist: (v: string) => void;
  onChangeBpm: (v: string) => void;
  onChangeLrcDraft: (v: string) => void;
  onSaveLrcDraft: () => void;
  onSelectTheme: (id: string, defaultSub?: SubtitleTheme) => void;
  onChangeShotCount: (n: ShotPreset) => void;
  onChangeAspect: (r: AspectRatio) => void;
  onChangeSubTheme: (s: SubtitleTheme) => void;
  onChangeCustom: (next: CustomThemeConfig) => void;
  onPrevStep: () => void;
  onSubmitQueue: () => void;
}

const CUSTOM_CARD: ThemeOption = {
  id: "custom",
  name: "+ 自定义原创主题",
  tagline: "自由描述你想要的画面意象，并定制 5 个核心像素色块",
  subtitle_theme: "dark",
  swatches: ["#141838", "#462b68", "#e08874", "#5ae8ff", "#ff5c8a"],
};

export const StepConfigPage: React.FC<StepConfigPageProps> = ({
  job,
  titleInput,
  artistInput,
  bpmInput,
  lrcDraft,
  lrcSaving,
  lrcSaveMsg,
  selectedThemeId,
  shotCount,
  aspectRatio,
  subtitleTheme,
  customTheme,
  submitting,
  errorMsg,
  onChangeTitle,
  onChangeArtist,
  onChangeBpm,
  onChangeLrcDraft,
  onSaveLrcDraft,
  onSelectTheme,
  onChangeShotCount,
  onChangeAspect,
  onChangeSubTheme,
  onChangeCustom,
  onPrevStep,
  onSubmitQueue,
}) => {
  const allThemes: ThemeOption[] = [...(job.suggested_themes || []), CUSTOM_CARD];
  const [lrcOpen, setLrcOpen] = useState(job.lyrics_source === "cloud_asr");

  const lyricsBadgeText =
    job.lyrics_source === "cloud_asr"
      ? `云端 ASR 自动识别 (${job.asr_meta?.model || "Whisper"})`
      : job.lyrics_source === "edited_lrc"
      ? "已手动校对 .LRC"
      : "用户上传 .LRC";

  const handleDownloadLrc = () => {
    const blob = new Blob([lrcDraft || ""], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${titleInput.trim() || job.title || "lyrics"}.lrc`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="stage-card">
      <div className="stage-header">
        <span className="stamp stamp-blue" style={{ width: "fit-content" }}>STEP 02 / 03</span>
        <h1 className="stage-title">选择 AI 自主构思主题与导出规格</h1>
        <p className="stage-desc">
          以下 5 套方案由 AI 根据《{job.title}》（{formatSec(job.duration)} / {job.lyrics.length} 句歌词）现场自主构思。选定后直接进入后台排队生成。
        </p>
      </div>

      {/* Compact single-row track info bar */}
      <div className="track-bar">
        <div className="field-group">
          <label className="field-label" htmlFor="cfg-title">歌曲片名</label>
          <input id="cfg-title" className="field-input" value={titleInput} onChange={(e) => onChangeTitle(e.target.value)} />
        </div>
        <div className="field-group">
          <label className="field-label" htmlFor="cfg-artist">歌手</label>
          <input id="cfg-artist" className="field-input" value={artistInput} placeholder="可选" onChange={(e) => onChangeArtist(e.target.value)} />
        </div>
        <div className="field-group">
          <label className="field-label" htmlFor="cfg-bpm">BPM 节拍</label>
          <input id="cfg-bpm" className="field-input" type="number" step="0.5" value={bpmInput} onChange={(e) => onChangeBpm(e.target.value)} />
        </div>
        <div className="field-group">
          <span className="field-label">快捷候选 BPM</span>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {(job.bpm_candidates || []).slice(0, 3).map(([v], idx) => (
              <button key={`${v}-${idx}`} type="button" className="btn btn-sm" onClick={() => onChangeBpm(String(v))}>
                {v}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Inspect / Edit / Export Timestamped LRC Lyrics (especially useful for Cloud ASR results) */}
      <div className="lrc-panel">
        <div className="lrc-panel-head">
          <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <span className={`stamp ${job.lyrics_source === "cloud_asr" ? "stamp-yellow" : "stamp-black"}`}>
              {lyricsBadgeText}
            </span>
            <span className="mono" style={{ fontSize: 13, fontWeight: 800 }}>
              共 {job.lyrics.length} 句时间轴歌词
            </span>
            {job.lyrics_source === "cloud_asr" && (
              <span style={{ fontSize: 13, color: "var(--ink-muted)" }}>
                建议核对识别文字与时间轴，可随时修改或导出 .LRC
              </span>
            )}
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="btn btn-sm" onClick={handleDownloadLrc} disabled={!lrcDraft.trim()}>
              <DownloadIcon size={14} />
              <span>导出 .LRC</span>
            </button>
            <button type="button" className="btn btn-sm btn-black" onClick={() => setLrcOpen((v) => !v)}>
              <EditIcon size={14} />
              <span>{lrcOpen ? "收起歌词编辑器" : "查看 / 编辑 LRC"}</span>
            </button>
          </div>
        </div>

        {lrcOpen && (
          <>
            <textarea
              className="lrc-editor-area"
              aria-label="LRC 歌词时间轴编辑框"
              value={lrcDraft}
              onChange={(e) => onChangeLrcDraft(e.target.value)}
              placeholder="[00:12.50] 第一句歌词"
              disabled={lrcSaving || submitting}
            />
            <div className="lrc-panel-actions">
              <span className="mono" style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                格式：[MM:SS.xx] 歌词文本（留空可渲染为无字幕纯器乐 MV）
              </span>
              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                {lrcSaveMsg && (
                  <span className="mono" style={{ fontSize: 12, fontWeight: 800, color: "var(--green)" }}>
                    {lrcSaveMsg}
                  </span>
                )}
                <button
                  type="button"
                  className="btn btn-sm btn-yellow"
                  disabled={lrcSaving || submitting}
                  onClick={onSaveLrcDraft}
                >
                  {lrcSaving ? "保存解析中..." : "保存歌词校对"}
                </button>
              </div>
            </div>
          </>
        )}
      </div>

      {/* Clean 3-column theme cards */}
      <div className="field-group">
        <span className="field-label">视觉主题（必选一项）</span>
        <div className="theme-cards-grid" role="radiogroup" aria-label="AI 自主构思视觉主题">
          {allThemes.map((t) => {
            const selected = selectedThemeId === t.id;
            return (
              <button
                key={t.id}
                type="button"
                role="radio"
                aria-checked={selected}
                className={`theme-pick ${selected ? "is-selected" : ""}`}
                onClick={() => onSelectTheme(t.id, t.subtitle_theme)}
              >
                <div className="swatch-strip" aria-hidden="true">
                  {(t.swatches || []).map((hex, i) => (
                    <span key={`${hex}-${i}`} style={{ backgroundColor: hex }} />
                  ))}
                </div>
                <div className="theme-pick-name">{t.name}</div>
                <div className="theme-pick-desc">{t.tagline}</div>
              </button>
            );
          })}
        </div>
      </div>

      {selectedThemeId === "custom" && (
        <div className="custom-panel">
          <div className="field-group">
            <label className="field-label" htmlFor="ct-name">自定义主题名称</label>
            <input
              id="ct-name"
              className="field-input"
              value={customTheme.name}
              onChange={(e) => onChangeCustom({ ...customTheme, name: e.target.value })}
            />
          </div>
          <div className="field-group">
            <label className="field-label" htmlFor="ct-prompt">画面创意与意象描述</label>
            <input
              id="ct-prompt"
              className="field-input"
              placeholder="例如：午夜雨后灯塔、深海鲸鱼与金色星尘，无人物纯空镜"
              value={customTheme.prompt}
              onChange={(e) => onChangeCustom({ ...customTheme, prompt: e.target.value })}
            />
          </div>
          <div className="color-grid">
            {(
              [
                ["sky_top", "天顶色"],
                ["sky_mid", "中景氛围"],
                ["sky_bot", "地平线"],
                ["accent", "主光点缀"],
                ["accent2", "高潮撞色"],
              ] as const
            ).map(([k, lbl]) => (
              <label key={k} className="field-group">
                <span className="field-label">{lbl}</span>
                <input
                  type="color"
                  value={customTheme[k]}
                  onChange={(e) => onChangeCustom({ ...customTheme, [k]: e.target.value })}
                />
              </label>
            ))}
          </div>
        </div>
      )}

      {/* Clean 3-column output specs */}
      <div className="specs-grid">
        <div className="field-group">
          <span className="field-label">分镜数量</span>
          <div className="seg-group">
            {([16, 24, 32] as ShotPreset[]).map((n) => (
              <button
                key={n}
                type="button"
                aria-pressed={shotCount === n}
                className={`seg-opt ${shotCount === n ? "is-selected" : ""}`}
                onClick={() => onChangeShotCount(n)}
              >
                {n} 镜
              </button>
            ))}
          </div>
        </div>

        <div className="field-group">
          <span className="field-label">导出画面比例</span>
          <div className="seg-group">
            {(
              [
                ["16:9", "16:9 横屏"],
                ["9:16", "9:16 竖屏"],
                ["1:1", "1:1 方形"],
              ] as [AspectRatio, string][]
            ).map(([val, lbl]) => (
              <button
                key={val}
                type="button"
                aria-pressed={aspectRatio === val}
                className={`seg-opt ${aspectRatio === val ? "is-selected" : ""}`}
                onClick={() => onChangeAspect(val)}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>

        <div className="field-group">
          <span className="field-label">字幕盒风格</span>
          <div className="seg-group">
            {(
              [
                ["dark", "暗夜高对比"],
                ["light", "暖调白蓝"],
              ] as [SubtitleTheme, string][]
            ).map(([val, lbl]) => (
              <button
                key={val}
                type="button"
                aria-pressed={subtitleTheme === val}
                className={`seg-opt ${subtitleTheme === val ? "is-selected" : ""}`}
                onClick={() => onChangeSubTheme(val)}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>
      </div>

      {errorMsg && (
        <div className="banner banner-error" role="alert" style={{ marginBottom: 0 }}>
          ERROR // {errorMsg}
        </div>
      )}

      <div className="stage-footer">
        <button type="button" className="btn" onClick={onPrevStep} disabled={submitting}>
          <ArrowLeftIcon size={18} />
          <span>上一步：重新上传</span>
        </button>

        <button
          type="button"
          className="btn btn-lg btn-red"
          disabled={!selectedThemeId || submitting}
          onClick={onSubmitQueue}
        >
          <span>{submitting ? "正在加入导出队列..." : `下一步：提交排队生成 (${shotCount}镜 · ${aspectRatio})`}</span>
          <ArrowRightIcon size={18} />
        </button>
      </div>
    </div>
  );
};

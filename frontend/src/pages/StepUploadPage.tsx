import React, { useState } from "react";
import { formatSec, searchOnlineMusic } from "../api";
import {
  ArrowLeftIcon,
  ArrowRightIcon,
  CloseIcon,
  LyricsIcon,
  SearchIcon,
  UploadIcon,
} from "../components/Icons";
import type { HealthInfo, OnlineMusicTrack } from "../types";

interface StepUploadPageProps {
  health: HealthInfo | null;
  audioFile: File | null;
  lrcFile: File | null;
  selectedOnlineTrack: OnlineMusicTrack | null;
  analyzing: boolean;
  errorMsg: string;
  hasActiveJob: boolean;
  onSelectAudio: (file: File | null) => void;
  onSelectLrc: (file: File | null) => void;
  onSelectOnlineTrack: (track: OnlineMusicTrack | null) => void;
  onBackHome: () => void;
  onNextAnalyze: () => void;
  onGoActiveJob: () => void;
}

export const StepUploadPage: React.FC<StepUploadPageProps> = ({
  health,
  audioFile,
  lrcFile,
  selectedOnlineTrack,
  analyzing,
  errorMsg,
  hasActiveJob,
  onSelectAudio,
  onSelectLrc,
  onSelectOnlineTrack,
  onBackHome,
  onNextAnalyze,
  onGoActiveJob,
}) => {
  const onlineEnabled = Boolean(health?.features?.online_music_enabled);
  const onlineSources = (health?.features?.online_music_sources || []).filter((s) => s.ready);
  const asrEnabled = health?.features?.asr_enabled ?? true;
  const asrReady = Boolean(health?.features?.asr_ready);
  const asrModel = health?.features?.asr_model || "whisper-large-v3-turbo";

  const [mode, setMode] = useState<"local" | "online">("local");
  const [dragAudio, setDragAudio] = useState(false);
  const [dragLrc, setDragLrc] = useState(false);

  const [query, setQuery] = useState("");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [searching, setSearching] = useState(false);
  const [searchErr, setSearchErr] = useState("");
  const [searchWarnings, setSearchWarnings] = useState<string[]>([]);
  const [results, setResults] = useState<OnlineMusicTrack[]>([]);
  const [hasSearched, setHasSearched] = useState(false);

  const effectiveMode = onlineEnabled ? mode : "local";

  const handleSwitchMode = (next: "local" | "online") => {
    setMode(next);
    if (next === "local") {
      onSelectOnlineTrack(null);
    } else {
      onSelectAudio(null);
    }
  };

  const handleSearch = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const q = query.trim();
    if (!q) {
      setSearchErr("请输入歌曲名、歌手名或风格关键词。");
      return;
    }
    setSearching(true);
    setSearchErr("");
    setSearchWarnings([]);
    try {
      const res = await searchOnlineMusic(q, sourceFilter);
      setResults(res.tracks || []);
      setSearchWarnings(res.warnings || []);
      setHasSearched(true);
    } catch (err) {
      setSearchErr((err as Error).message);
      setResults([]);
    } finally {
      setSearching(false);
    }
  };

  const hasAudioInput = effectiveMode === "local" ? Boolean(audioFile) : Boolean(selectedOnlineTrack);
  const willUseCloudAsr = hasAudioInput && !lrcFile;
  const maxMb = health?.limits?.max_upload_mb ?? 30;
  const maxMins = Math.round((health?.limits?.max_duration_sec ?? 420) / 60);

  return (
    <div className="page-narrow">
      <div className="stage-card">
        <div className="stage-header">
          <span className="stamp stamp-black" style={{ width: "fit-content" }}>STEP 01 / 03</span>
          <h1 className="stage-title">
            {onlineEnabled ? "上传音频或在线搜歌（歌词可选）" : "上传音乐文件（歌词可选）"}
          </h1>
          <p className="stage-desc">
            支持 MP3 / FLAC / WAV / M4A / OGG（≤ {maxMb}MB、≤ {maxMins} 分钟）。.LRC 歌词文件为可选项：不上传时将尝试调用云端 ASR 自动识别并生成时间戳歌词。
          </p>
        </div>

        {hasActiveJob && (
          <div className="banner banner-info" style={{ marginBottom: 0, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <span>当前设备已有 1 个正在生成的视频任务（每设备最多并行 1 个任务）。</span>
            <button type="button" className="btn btn-sm btn-black" onClick={onGoActiveJob}>
              查看当前进度
            </button>
          </div>
        )}

        {/* Independent optional switch: hidden cleanly when ONLINE_MUSIC_ENABLED=false */}
        {onlineEnabled && (
          <div className="mode-tabs" role="tablist" aria-label="音频导入方式">
            <button
              type="button"
              role="tab"
              aria-selected={effectiveMode === "local"}
              className={`mode-tab ${effectiveMode === "local" ? "is-active" : ""}`}
              onClick={() => handleSwitchMode("local")}
              disabled={analyzing}
            >
              <UploadIcon size={18} />
              <span>本地上传音频</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={effectiveMode === "online"}
              className={`mode-tab ${effectiveMode === "online" ? "is-active" : ""}`}
              onClick={() => handleSwitchMode("online")}
              disabled={analyzing}
            >
              <SearchIcon size={18} />
              <span>在线搜歌导入（可选）</span>
            </button>
          </div>
        )}

        {/* MODE A: LOCAL UPLOAD (Always works independently) */}
        {effectiveMode === "local" && (
          <div className="upload-pair">
            <div className="drop-card-wrap">
              <label
                className={`drop-card ${dragAudio ? "is-dragover" : ""} ${audioFile ? "is-loaded" : ""}`}
                onDragOver={(e) => { e.preventDefault(); setDragAudio(true); }}
                onDragLeave={() => setDragAudio(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragAudio(false);
                  if (e.dataTransfer.files?.[0]) onSelectAudio(e.dataTransfer.files[0]);
                }}
              >
                <input
                  type="file"
                  accept="audio/*,.flac,.mp3,.wav,.m4a,.ogg,.aac,.webm"
                  hidden
                  onChange={(e) => { if (e.target.files?.[0]) onSelectAudio(e.target.files[0]); }}
                />
                <UploadIcon size={32} />
                <div className="drop-card-title">
                  {audioFile ? audioFile.name : "选择或拖入音频文件（必需）"}
                </div>
                <div className="drop-card-sub">
                  {audioFile
                    ? `${(audioFile.size / 1048576).toFixed(2)} MB · 已就绪`
                    : "自动分析 BPM、小节网格与频段能量"}
                </div>
              </label>
              {audioFile && (
                <button
                  type="button"
                  className="btn drop-card-clear"
                  onClick={() => onSelectAudio(null)}
                  disabled={analyzing}
                >
                  <CloseIcon size={13} />
                  <span>移除音频</span>
                </button>
              )}
            </div>

            <div className="drop-card-wrap">
              <label
                className={`drop-card ${dragLrc ? "is-dragover" : ""} ${lrcFile ? "is-loaded" : ""}`}
                onDragOver={(e) => { e.preventDefault(); setDragLrc(true); }}
                onDragLeave={() => setDragLrc(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragLrc(false);
                  if (e.dataTransfer.files?.[0]) onSelectLrc(e.dataTransfer.files[0]);
                }}
              >
                <input
                  type="file"
                  accept=".lrc,.txt"
                  hidden
                  onChange={(e) => { if (e.target.files?.[0]) onSelectLrc(e.target.files[0]); }}
                />
                <LyricsIcon size={32} />
                <div className="drop-card-title">
                  {lrcFile ? lrcFile.name : "选择或拖入 .LRC 歌词（可选）"}
                </div>
                <div className="drop-card-sub">
                  {lrcFile
                    ? "已上传 .LRC · 将优先使用你的歌词（不调用云端识别）"
                    : asrReady
                    ? `不上传将自动调用云端 ASR (${asrModel}) 生成时间戳 LRC`
                    : "可选上传；当前服务端未配置 ASR_API_KEY，不传将无法自动识别"}
                </div>
              </label>
              {lrcFile && (
                <button
                  type="button"
                  className="btn drop-card-clear"
                  onClick={() => onSelectLrc(null)}
                  disabled={analyzing}
                >
                  <CloseIcon size={13} />
                  <span>移除歌词（改用云端识别）</span>
                </button>
              )}
            </div>
          </div>
        )}

        {/* MODE B: OPTIONAL ONLINE LEGAL MUSIC SEARCH & IMPORT */}
        {effectiveMode === "online" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <form className="search-bar-row" onSubmit={handleSearch}>
              <input
                type="text"
                className="field-input"
                placeholder="输入歌曲名、歌手名或风格关键词（如 piano、lofi、周杰伦）..."
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                disabled={searching || analyzing}
                aria-label="在线音乐搜索关键词"
              />
              <button type="submit" className="btn btn-black" disabled={searching || analyzing}>
                <SearchIcon size={16} />
                <span>{searching ? "搜索中..." : "搜索曲目"}</span>
              </button>
            </form>

            <div className="source-filter-row" role="group" aria-label="筛选合法音乐来源">
              <span className="field-label" style={{ marginRight: 4 }}>来源：</span>
              <button
                type="button"
                className={`source-chip ${sourceFilter === "all" ? "is-active" : ""}`}
                onClick={() => setSourceFilter("all")}
              >
                全部已启用 ({onlineSources.length})
              </button>
              {onlineSources.map((src) => (
                <button
                  key={src.id}
                  type="button"
                  className={`source-chip ${sourceFilter === src.id ? "is-active" : ""}`}
                  onClick={() => setSourceFilter(src.id)}
                >
                  {src.name}
                </button>
              ))}
            </div>

            <div className="rule-note">
              <strong>合法来源说明：</strong>
              仅接入符合服务条款的公开音乐来源——Audius / Jamendo（CC 授权）提供创作者开放的完整曲目；iTunes 官方曲库受版权与地区限制仅提供 <strong>30 秒官方试听片段</strong>。无法合法获取的曲目将明确标示不可导入。
            </div>

            {searchErr && (
              <div className="banner banner-error" role="alert" style={{ marginBottom: 0 }}>
                SEARCH ERROR // {searchErr}
              </div>
            )}

            {searchWarnings.length > 0 && (
              <div className="banner banner-info" style={{ marginBottom: 0 }}>
                部分来源受限：{searchWarnings.join("；")}
              </div>
            )}

            {selectedOnlineTrack && (
              <div className="selected-online-box">
                <div>
                  <div className="field-label">已选定在线曲目</div>
                  <div style={{ fontWeight: 900, fontSize: 16 }}>
                    《{selectedOnlineTrack.title}》 — {selectedOnlineTrack.artist}
                  </div>
                  <div className="mono" style={{ fontSize: 12 }}>
                    {selectedOnlineTrack.source_label} · {selectedOnlineTrack.audio_badge} · {formatSec(selectedOnlineTrack.duration)}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => onSelectOnlineTrack(null)}
                  disabled={analyzing}
                >
                  取消选择
                </button>
              </div>
            )}

            {hasSearched && results.length === 0 && !searchErr && (
              <div className="rule-note">未搜索到匹配曲目，请尝试更换中/英文关键词或切换来源。</div>
            )}

            {results.length > 0 && (
              <div className="track-results" role="list" aria-label="在线音乐搜索结果">
                {results.map((tr) => {
                  const isSel =
                    selectedOnlineTrack?.source === tr.source &&
                    selectedOnlineTrack?.track_id === tr.track_id;
                  return (
                    <div
                      key={`${tr.source}-${tr.track_id}`}
                      role="listitem"
                      className={`track-result-card ${isSel ? "is-selected" : ""} ${!tr.importable ? "is-disabled" : ""}`}
                    >
                      {tr.cover_url ? (
                        <img className="track-cover" src={tr.cover_url} alt="" loading="lazy" />
                      ) : (
                        <div className="track-cover-placeholder">AUDIO</div>
                      )}

                      <div className="track-meta">
                        <div className="track-title-line">{tr.title}</div>
                        <div className="track-sub-line">
                          {tr.artist}
                          {tr.album ? ` · ${tr.album}` : ""} · {formatSec(tr.duration)}
                        </div>
                        <div className="track-badges">
                          <span className="stamp stamp-black">{tr.source_label}</span>
                          <span className={`stamp ${tr.audio_type === "preview_30s" ? "stamp-yellow" : "stamp-green"}`}>
                            {tr.audio_badge}
                          </span>
                          {tr.attribution_url && (
                            <a
                              href={tr.attribution_url}
                              target="_blank"
                              rel="noreferrer"
                              className="mono"
                              style={{ fontSize: 11, color: "var(--blue)", alignSelf: "center" }}
                            >
                              来源页 ↗
                            </a>
                          )}
                        </div>
                        {!tr.importable && tr.unavailable_reason && (
                          <div style={{ fontSize: 12, color: "var(--red)", fontWeight: 700, marginTop: 2 }}>
                            不可导入：{tr.unavailable_reason}
                          </div>
                        )}
                        {tr.preview_url && (
                          <audio
                            className="track-audio-preview"
                            controls
                            preload="none"
                            src={tr.preview_url}
                          />
                        )}
                      </div>

                      <button
                        type="button"
                        className={`btn btn-sm ${isSel ? "btn-black" : "btn-yellow"}`}
                        disabled={!tr.importable || analyzing}
                        onClick={() => onSelectOnlineTrack(tr)}
                      >
                        {!tr.importable ? "不可获取" : isSel ? "已选定 ✓" : "选定此曲"}
                      </button>
                    </div>
                  );
                })}
              </div>
            )}

            {/* Optional local LRC attachment even when importing online track */}
            <div className="drop-card-wrap">
              <label
                className={`drop-card ${dragLrc ? "is-dragover" : ""} ${lrcFile ? "is-loaded" : ""}`}
                style={{ minHeight: 116, padding: "18px 20px" }}
                onDragOver={(e) => { e.preventDefault(); setDragLrc(true); }}
                onDragLeave={() => setDragLrc(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragLrc(false);
                  if (e.dataTransfer.files?.[0]) onSelectLrc(e.dataTransfer.files[0]);
                }}
              >
                <input
                  type="file"
                  accept=".lrc,.txt"
                  hidden
                  onChange={(e) => { if (e.target.files?.[0]) onSelectLrc(e.target.files[0]); }}
                />
                <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                  <LyricsIcon size={24} />
                  <div>
                    <div className="drop-card-title" style={{ fontSize: 15 }}>
                      {lrcFile ? `已附加本地歌词：${lrcFile.name}` : "附加本地 .LRC 歌词（可选）"}
                    </div>
                    <div className="drop-card-sub" style={{ fontSize: 13 }}>
                      {lrcFile
                        ? "将优先使用你上传的 .LRC 文件"
                        : asrReady
                        ? `不附加则导入后自动使用云端 ASR (${asrModel}) 识别生成 LRC`
                        : "未配置云端 ASR 密钥时，建议附带 .LRC 歌词文件"}
                    </div>
                  </div>
                </div>
              </label>
              {lrcFile && (
                <button
                  type="button"
                  className="btn drop-card-clear"
                  onClick={() => onSelectLrc(null)}
                  disabled={analyzing}
                >
                  <CloseIcon size={13} />
                  <span>移除歌词</span>
                </button>
              )}
            </div>
          </div>
        )}

        {/* Transparent priority & ASR availability guidance */}
        <div className="rule-note">
          <strong>歌词优先规则：</strong>
          同时提供音频与 <code>.LRC</code> 时，<strong>优先使用上传的 .LRC</strong>；仅提供音频时自动调用云端 ASR 生成带时间戳的 <code>.LRC</code>，并可在下一步查看与校对编辑。
          {!asrEnabled && "（当前服务端已关闭云端 ASR，请上传 .LRC 歌词文件。）"}
          {asrEnabled && !asrReady && "（提示：当前后端尚未配置 ASR_API_KEY，直接提交仅音频将提示配置或请先上传 .LRC。）"}
        </div>

        {errorMsg && (
          <div className="banner banner-error" role="alert" style={{ marginBottom: 0 }}>
            ERROR // {errorMsg}
          </div>
        )}

        <div className="stage-footer">
          <button type="button" className="btn" onClick={onBackHome} disabled={analyzing}>
            <ArrowLeftIcon size={18} />
            <span>返回首页</span>
          </button>

          <button
            type="button"
            className="btn btn-lg btn-yellow"
            disabled={!hasAudioInput || analyzing || hasActiveJob}
            onClick={onNextAnalyze}
          >
            <span>
              {analyzing
                ? willUseCloudAsr
                  ? "正在云端识别 LRC 并由 AI 构思主题..."
                  : "正在分析音轨并由 AI 构思主题..."
                : willUseCloudAsr
                ? "下一步：云端识别歌词并构思主题"
                : "下一步：AI 分析与主题构思"}
            </span>
            <ArrowRightIcon size={18} />
          </button>
        </div>
      </div>
    </div>
  );
};

import React, { useState } from "react";
import { ArrowLeftIcon, ArrowRightIcon, LyricsIcon, UploadIcon } from "../components/Icons";

interface StepUploadPageProps {
  audioFile: File | null;
  lrcFile: File | null;
  analyzing: boolean;
  errorMsg: string;
  hasActiveJob: boolean;
  onSelectAudio: (file: File) => void;
  onSelectLrc: (file: File) => void;
  onBackHome: () => void;
  onNextAnalyze: () => void;
  onGoActiveJob: () => void;
}

export const StepUploadPage: React.FC<StepUploadPageProps> = ({
  audioFile,
  lrcFile,
  analyzing,
  errorMsg,
  hasActiveJob,
  onSelectAudio,
  onSelectLrc,
  onBackHome,
  onNextAnalyze,
  onGoActiveJob,
}) => {
  const [dragAudio, setDragAudio] = useState(false);
  const [dragLrc, setDragLrc] = useState(false);

  return (
    <div className="page-narrow">
      <div className="stage-card">
        <div className="stage-header">
          <span className="stamp stamp-black" style={{ width: "fit-content" }}>STEP 01 / 03</span>
          <h1 className="stage-title">上传音乐与 .LRC 歌词</h1>
          <p className="stage-desc">
            支持 MP3 / FLAC / WAV / M4A（≤ 30MB、≤ 7 分钟），需同时上传带时间轴的 .LRC 歌词文件。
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

        <div className="upload-pair">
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
              accept="audio/*,.flac,.mp3,.wav,.m4a,.ogg"
              hidden
              onChange={(e) => { if (e.target.files?.[0]) onSelectAudio(e.target.files[0]); }}
            />
            <UploadIcon size={32} />
            <div className="drop-card-title">
              {audioFile ? audioFile.name : "选择或拖入音频文件（必需）"}
            </div>
            <div className="drop-card-sub">
              {audioFile ? `${(audioFile.size / 1048576).toFixed(2)} MB · 已就绪` : "自动分析 BPM、小节网格与频段能量"}
            </div>
          </label>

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
              {lrcFile ? lrcFile.name : "选择或拖入 .LRC 歌词（必需）"}
            </div>
            <div className="drop-card-sub">
              {lrcFile ? "歌词文件已载入 · 将自动过滤版权行" : "用于 AI 自主构思主题与精准同步点阵字幕"}
            </div>
          </label>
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
            disabled={!audioFile || !lrcFile || analyzing || hasActiveJob}
            onClick={onNextAnalyze}
          >
            <span>{analyzing ? "正在分析音轨并由 AI 构思主题..." : "下一步：AI 分析与主题构思"}</span>
            <ArrowRightIcon size={18} />
          </button>
        </div>
      </div>
    </div>
  );
};

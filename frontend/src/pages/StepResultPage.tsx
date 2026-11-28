import React from "react";
import { ACTIVE_STATUSES, formatRemainingTtl, withDeviceParam } from "../api";
import { ArrowLeftIcon, DownloadIcon } from "../components/Icons";
import type { JobRecord } from "../types";

interface StepResultPageProps {
  job: JobRecord;
  onBackHome: () => void;
  onStartNew: () => void;
  onOpenHistory: () => void;
}

const MILESTONES = [
  { key: "queued", label: "01 进入队列" },
  { key: "generating", label: "02 AI 创作画面" },
  { key: "rendering", label: "03 渲染像素帧" },
  { key: "verifying", label: "04 质检出片" },
];

function milestoneRank(status: string): number {
  switch (status) {
    case "queued": return 0;
    case "generating": return 1;
    case "rendering": return 2;
    case "verifying": return 3;
    case "completed": return 4;
    default: return -1;
  }
}

export const StepResultPage: React.FC<StepResultPageProps> = ({
  job,
  onBackHome,
  onStartNew,
  onOpenHistory,
}) => {
  const isRunning = ACTIVE_STATUSES.has(job.status);
  const isExpired = job.files_deleted || job.status === "expired";
  const isDone = job.status === "completed" && Boolean(job.video_url) && !isExpired;
  const pct = isDone ? 100 : Math.max(0, Math.min(100, Number(job.progress || 0)));
  const rank = milestoneRank(job.status);
  const videoSrc = withDeviceParam(job.video_url);
  const r = job.verify_report;

  return (
    <div className="stage-card">
      <div className="stage-header">
        <span className={`stamp ${isDone ? "stamp-green" : isExpired || job.status === "failed" ? "stamp-red" : "stamp-yellow"}`} style={{ width: "fit-content" }}>
          STEP 03 / 03 · {isDone ? "已完成" : isRunning ? "后台生成中" : isExpired ? "已过期清理" : job.status.toUpperCase()}
        </span>
        <h1 className="stage-title">{job.title || job.audio_filename}</h1>
        <p className="stage-desc">
          主题：{job.theme_name || "--"} · {job.shot_count} 分镜 · {job.aspect_ratio} · {formatRemainingTtl(job.expires_at)}
        </p>
      </div>

      {isRunning && (
        <div className="progress-hero" aria-live="polite">
          <div className="progress-top">
            <span style={{ fontSize: 16, fontWeight: 800 }}>{job.stage}</span>
            <span className="pct-giant">
              {job.status === "queued" && job.queue_position > 0 ? `#${job.queue_position}` : `${pct}%`}
            </span>
          </div>

          <div className="bar-track" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
            <div className="bar-fill" style={{ width: `${pct}%` }} />
          </div>

          <div className="milestone-row">
            {MILESTONES.map((m, idx) => {
              const cls = idx < rank ? "milestone is-done" : idx === rank ? "milestone is-now" : "milestone";
              return <div key={m.key} className={cls}>{m.label}</div>;
            })}
          </div>

          <div className="banner banner-info" style={{ marginBottom: 0 }}>
            任务正在服务器后台独立执行。你可以放心返回首页，生成完成后页面会自动弹出回调通知，成片将保留 2 小时供下载。
          </div>
        </div>
      )}

      {job.status === "failed" && (
        <div className="banner banner-error" role="alert" style={{ marginBottom: 0 }}>
          GENERATION FAILED // {job.error || "生成过程发生异常，请返回重新尝试"}
        </div>
      )}

      {isExpired && (
        <div className="banner banner-info" style={{ marginBottom: 0 }}>
          该视频成片已超过 2 小时保留期并由系统自动删除。任务记录保留在当前设备历史中。
        </div>
      )}

      {isDone && (
        <div className="result-grid">
          <div className="player-frame">
            <video src={videoSrc} controls playsInline />
          </div>

          <div className="meta-card">
            <span className={`stamp ${r?.passed ? "stamp-green" : "stamp-yellow"}`} style={{ textAlign: "center" }}>
              {r?.passed ? "QA GATE // PASSED" : "RENDER COMPLETED"}
            </span>

            <div>
              <div className="meta-row">
                <span>成片大小</span>
                <span className="mono">{r?.size_mb ?? "--"} MB</span>
              </div>
              <div className="meta-row">
                <span>分辨率 / 帧率</span>
                <span className="mono">{r?.resolution ?? "--"} @ {r?.fps ?? "30"}fps</span>
              </div>
              <div className="meta-row">
                <span>音画同步误差</span>
                <span className="mono">{r?.sync_delta_sec ? `Δ ${r.sync_delta_sec.v_vs_src}s` : "--"}</span>
              </div>
              <div className="meta-row">
                <span>视频保留期</span>
                <span className="mono">{formatRemainingTtl(job.expires_at)}</span>
              </div>
            </div>

            <a className="btn btn-lg btn-yellow" href={`${videoSrc}&download=true`} download>
              <DownloadIcon size={20} />
              <span>下载成片 MP4</span>
            </a>
          </div>
        </div>
      )}

      <div className="stage-footer">
        <button type="button" className="btn" onClick={onBackHome}>
          <ArrowLeftIcon size={18} />
          <span>返回首页</span>
        </button>

        <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
          <button type="button" className="btn" onClick={onOpenHistory}>
            <span>全部任务记录</span>
          </button>
          {!isRunning && (
            <button type="button" className="btn btn-black" onClick={onStartNew}>
              <span>制作新视频</span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
};

import React from "react";
import { ACTIVE_STATUSES, formatRemainingTtl } from "../api";
import { ArrowLeftIcon } from "../components/Icons";
import type { JobRecord } from "../types";

interface HistoryPageProps {
  loading: boolean;
  jobs: JobRecord[];
  onBackHome: () => void;
  onStartNew: () => void;
  onOpenJob: (job: JobRecord) => void;
}

const STATUS_ZH: Record<string, string> = {
  analyzed: "待提交",
  queued: "排队中",
  generating: "AI 创作中",
  rendering: "渲染中",
  verifying: "质检中",
  completed: "已完成",
  failed: "失败",
  expired: "已过期清理",
};

export const HistoryPage: React.FC<HistoryPageProps> = ({
  loading,
  jobs,
  onBackHome,
  onStartNew,
  onOpenJob,
}) => {
  return (
    <div className="page-narrow">
      <div className="stage-card">
        <div className="stage-header">
          <span className="stamp stamp-black" style={{ width: "fit-content" }}>DEVICE HISTORY</span>
          <h1 className="stage-title">本机任务记录</h1>
          <p className="stage-desc">
            免登录自动绑定当前浏览器设备；仅保留任务记录与成片视频文件（成片保留 2 小时后自动物理删除）。
          </p>
        </div>

        {loading ? (
          <div className="banner banner-info" style={{ marginBottom: 0 }}>正在读取任务记录...</div>
        ) : jobs.length === 0 ? (
          <div className="banner banner-info" style={{ marginBottom: 0 }}>
            当前设备还没有生成记录，点击下方按钮立即创作第一支原创像素 MV。
          </div>
        ) : (
          <div className="history-stack">
            {jobs.map((j) => {
              const running = ACTIVE_STATUSES.has(j.status);
              const done = j.status === "completed" && !j.files_deleted;
              const stampCls = done ? "stamp-green" : running ? "stamp-yellow" : j.files_deleted || j.status === "failed" ? "stamp-red" : "stamp-black";
              return (
                <div key={j.job_id} className="history-card">
                  <div className="history-info">
                    <div className="history-title">{j.title || j.audio_filename}</div>
                    <div className="history-sub">
                      {j.theme_name || "未选主题"} · {j.shot_count} 镜 · {j.aspect_ratio} · {formatRemainingTtl(j.expires_at)}
                    </div>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <span className={`stamp ${stampCls}`}>
                      {running ? `${STATUS_ZH[j.status]} ${j.progress}%` : STATUS_ZH[j.status] || j.status}
                    </span>
                    <button type="button" className="btn btn-sm btn-black" onClick={() => onOpenJob(j)}>
                      {done ? "播放 / 下载" : running ? "查看进度" : "打开记录"}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        <div className="stage-footer">
          <button type="button" className="btn" onClick={onBackHome}>
            <ArrowLeftIcon size={18} />
            <span>返回首页</span>
          </button>
          <button type="button" className="btn btn-yellow" onClick={onStartNew}>
            <span>新建视频任务</span>
          </button>
        </div>
      </div>
    </div>
  );
};

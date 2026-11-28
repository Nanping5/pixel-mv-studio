import React from "react";
import { ACTIVE_STATUSES } from "../api";
import type { JobRecord } from "../types";
import { ArrowRightIcon } from "../components/Icons";

interface HomePageProps {
  activeJob: JobRecord | null;
  onStart: () => void;
  onOpenActiveJob: () => void;
  onOpenHistory: () => void;
}

export const HomePage: React.FC<HomePageProps> = ({
  activeJob,
  onStart,
  onOpenActiveJob,
  onOpenHistory,
}) => {
  const hasRunning = Boolean(activeJob && ACTIVE_STATUSES.has(activeJob.status));

  return (
    <div className="page-container">
      <section className="hero-card" aria-labelledby="hero-heading">
        <span className="hero-kicker">16-BIT PIXEL ART // AI-DIRECTED MUSIC VIDEO</span>
        <h1 id="hero-heading" className="hero-title">
          上传音乐，
          <br />
          生成原创像素 MV。
        </h1>
        <p className="hero-lead">
          不套用固定模板。只传音频即可自动识别带时间轴歌词；AI 读取节拍与歌词意象，自主构思视觉主题与每一幕高密度像素动画。
        </p>

        <div className="hero-cta-row">
          <button type="button" className="btn btn-lg btn-yellow" onClick={onStart}>
            <span>开始使用</span>
            <ArrowRightIcon size={20} />
          </button>

          {hasRunning && activeJob && (
            <button type="button" className="btn btn-lg btn-black" onClick={onOpenActiveJob}>
              <span>查看进行中任务 ({activeJob.progress}%)</span>
            </button>
          )}

          <button type="button" className="btn btn-lg" onClick={onOpenHistory}>
            <span>本机任务记录</span>
          </button>
        </div>
      </section>

      <section className="home-section" aria-labelledby="flow-heading">
        <h2 id="flow-heading" className="section-label">使用流程 // WORKFLOW</h2>
        <div className="flow-grid">
          <article className="flow-card">
            <span className="flow-num">01</span>
            <h3>上传音轨，歌词可选</h3>
            <p>只传音频时自动调用云端 ASR 生成 LRC；也支持手动上传标准时间轴歌词。随后解析 BPM 并构思 5 套像素主题。</p>
          </article>

          <article className="flow-card">
            <span className="flow-num">02</span>
            <h3>选主题与导出规格</h3>
            <p>挑选心仪主题（或自定义创意与色卡），设定 16 / 24 / 32 分镜密度与 16:9 / 9:16 / 1:1 画面比例。</p>
          </article>

          <article className="flow-card">
            <span className="flow-num">03</span>
            <h3>后台排队自动出片</h3>
            <p>提交后即刻进入后台队列生成，返回首页也不中断；成片完成后自动回调提醒并开放 2 小时下载。</p>
          </article>
        </div>
      </section>

      <section className="home-section" aria-labelledby="feat-heading">
        <h2 id="feat-heading" className="section-label">核心特性 // FEATURES</h2>
        <div className="feature-strip">
          <div className="feature-cell">
            <strong>AI 自主原创，拒绝预设模板</strong>
            <span>每首歌的主题与每一幕像素代码均由 AI 根据真实歌词与节奏现场创作。</span>
          </div>
          <div className="feature-cell">
            <strong>节拍耦合与精准点阵字幕</strong>
            <span>整数倍锐利像素、Bayer 抖动渐变与实时节拍联动，严格对齐手动或 ASR 自动生成的时间轴。</span>
          </div>
          <div className="feature-cell">
            <strong>免登录 · 设备绑定 · 2 小时清理</strong>
            <span>无需注册即可使用；每设备最多并行 1 个任务，仅保留任务记录与成片 MP4（2 小时自动销毁）。</span>
          </div>
        </div>
      </section>
    </div>
  );
};

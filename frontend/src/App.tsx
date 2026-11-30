import React, { useEffect, useRef, useState } from "react";
import {
  ACTIVE_STATUSES,
  DEVICE_ID,
  fetchDeviceJobs,
  fetchHealth,
  fetchJob,
  importOnlineTrack,
  submitRenderJob,
  updateJobLyrics,
  uploadTrack,
  withDeviceParam,
} from "./api";
import { CloseIcon, HistoryIcon } from "./components/Icons";
import { HistoryPage } from "./pages/HistoryPage";
import { HomePage } from "./pages/HomePage";
import { StepConfigPage } from "./pages/StepConfigPage";
import { StepResultPage } from "./pages/StepResultPage";
import { StepUploadPage } from "./pages/StepUploadPage";
import type {
  AspectRatio,
  CustomThemeConfig,
  DeviceEventPayload,
  HealthInfo,
  JobRecord,
  OnlineMusicTrack,
  ShotPreset,
  SubtitleTheme,
} from "./types";

type RouteView = "home" | "step1" | "step2" | "step3" | "history";

const DEFAULT_CUSTOM_THEME: CustomThemeConfig = {
  name: "我的原创像素世界",
  prompt: "",
  sky_top: "#141838",
  sky_mid: "#462b68",
  sky_bot: "#e08874",
  accent: "#5ae8ff",
  accent2: "#ff5c8a",
  subtitle_theme: "dark",
};

const WIZARD_STEPS = [
  { id: 1, label: "上传音轨与歌词" },
  { id: 2, label: "选主题与规格" },
  { id: 3, label: "排队生成与下载" },
];

export default function App() {
  const [route, setRoute] = useState<RouteView>("home");
  const [health, setHealth] = useState<HealthInfo | null>(null);

  const [audioFile, setAudioFile] = useState<File | null>(null);
  const [lrcFile, setLrcFile] = useState<File | null>(null);
  const [selectedOnlineTrack, setSelectedOnlineTrack] = useState<OnlineMusicTrack | null>(null);
  const [currentJob, setCurrentJob] = useState<JobRecord | null>(null);
  const [activeJob, setActiveJob] = useState<JobRecord | null>(null);
  const [completedToast, setCompletedToast] = useState<DeviceEventPayload | null>(null);

  const [titleInput, setTitleInput] = useState("");
  const [artistInput, setArtistInput] = useState("");
  const [bpmInput, setBpmInput] = useState("");
  const [lrcDraft, setLrcDraft] = useState("");
  const [lrcSaving, setLrcSaving] = useState(false);
  const [lrcSaveMsg, setLrcSaveMsg] = useState("");
  const [selectedThemeId, setSelectedThemeId] = useState<string | null>(null);
  const [shotCount, setShotCount] = useState<ShotPreset>(16);
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>("16:9");
  const [subtitleTheme, setSubtitleTheme] = useState<SubtitleTheme>("dark");
  const [customTheme, setCustomTheme] = useState<CustomThemeConfig>(DEFAULT_CUSTOM_THEME);

  const [analyzing, setAnalyzing] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [uploadErr, setUploadErr] = useState("");
  const [configErr, setConfigErr] = useState("");

  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyJobs, setHistoryJobs] = useState<JobRecord[]>([]);

  const routeRef = useRef(route);
  const currentJobIdRef = useRef<string | null>(null);
  routeRef.current = route;
  currentJobIdRef.current = currentJob?.job_id ?? null;

  const syncDeviceSnapshot = async () => {
    try {
      const { jobs } = await fetchDeviceJobs();
      setHistoryJobs(jobs || []);
      const running = (jobs || []).find((j) => ACTIVE_STATUSES.has(j.status)) || null;
      setActiveJob(running);
    } catch {
      // ignore transient network errors
    }
  };

  // Global device-level SSE stream: keeps background progress & auto-completion callback alive across all pages!
  useEffect(() => {
    fetchHealth().then(setHealth).catch(() => setHealth(null));
    syncDeviceSnapshot();

    const es = new EventSource(withDeviceParam("/api/devices/events"));
    es.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data) as DeviceEventPayload;
        const mergeInto = (prev: JobRecord | null): JobRecord | null => {
          if (!prev || prev.job_id !== msg.job_id) return prev;
          return {
            ...prev,
            status: msg.status,
            progress: msg.progress,
            queue_position: msg.queue_position,
            stage: msg.stage,
            theme_name: msg.theme_name ?? prev.theme_name,
            shot_count: msg.shot_count ?? prev.shot_count,
            aspect_ratio: msg.aspect_ratio ?? prev.aspect_ratio,
            video_url: msg.video_url ?? prev.video_url,
            expires_at: msg.expires_at ?? prev.expires_at,
            verify_report: msg.verify_report ?? prev.verify_report,
            storyboard: msg.storyboard ?? prev.storyboard,
            error: msg.error ?? prev.error,
          };
        };

        setCurrentJob((prev) => mergeInto(prev));
        setHistoryJobs((list) => list.map((j) => (j.job_id === msg.job_id ? (mergeInto(j) as JobRecord) : j)));

        if (ACTIVE_STATUSES.has(msg.status)) {
          setActiveJob((prev) => {
            if (prev && prev.job_id === msg.job_id) return mergeInto(prev);
            return {
              job_id: msg.job_id,
              device_id: DEVICE_ID,
              status: msg.status,
              progress: msg.progress,
              stage: msg.stage,
              created_at: Date.now() / 1000,
              expires_at: msg.expires_at || Date.now() / 1000 + 7200,
              files_deleted: false,
              audio_filename: msg.title,
              title: msg.title,
              artist: "",
              duration: 0,
              bpm: 120,
              bpm_candidates: [],
              lyrics: [],
              suggested_themes: [],
              theme_id: null,
              theme_name: msg.theme_name || null,
              shot_count: msg.shot_count || 16,
              aspect_ratio: msg.aspect_ratio || "16:9",
              subtitle_theme: "dark",
              storyboard: msg.storyboard || null,
              video_url: msg.video_url || null,
              verify_report: msg.verify_report || null,
              queue_position: msg.queue_position,
              error: msg.error || null,
            };
          });
        } else {
          setActiveJob((prev) => (prev && prev.job_id === msg.job_id ? null : prev));
          if (msg.status === "completed") {
            // Auto callback notification whenever background video finishes!
            if (!(routeRef.current === "step3" && currentJobIdRef.current === msg.job_id)) {
              setCompletedToast(msg);
            }
            syncDeviceSnapshot();
          } else if (msg.status === "failed") {
            setCompletedToast(msg);
            syncDeviceSnapshot();
          }
        }
      } catch {
        // ignore parse errors
      }
    };

    return () => {
      es.close();
    };
  }, []);

  const openJobDetail = async (jobOrId: JobRecord | string) => {
    const jid = typeof jobOrId === "string" ? jobOrId : jobOrId.job_id;
    try {
      const fresh = await fetchJob(jid);
      setCurrentJob(fresh);
      setTitleInput(fresh.title || "");
      setArtistInput(fresh.artist || "");
      setBpmInput(String(fresh.bpm));
      setLrcDraft(fresh.lrc_text || "");
      setLrcSaveMsg("");
      setSelectedThemeId(fresh.theme_id);
      setShotCount((fresh.shot_count || 16) as ShotPreset);
      setAspectRatio(fresh.aspect_ratio || "16:9");
      setSubtitleTheme(fresh.subtitle_theme || "dark");
      setRoute(fresh.status === "analyzed" ? "step2" : "step3");
      window.scrollTo(0, 0);
    } catch {
      if (typeof jobOrId !== "string") {
        setCurrentJob(jobOrId);
        setLrcDraft(jobOrId.lrc_text || "");
        setRoute(jobOrId.status === "analyzed" ? "step2" : "step3");
      }
    }
  };

  const goStartNew = () => {
    setUploadErr("");
    setConfigErr("");
    setAudioFile(null);
    setLrcFile(null);
    setSelectedOnlineTrack(null);
    setLrcDraft("");
    setLrcSaveMsg("");
    setSelectedThemeId(null);
    setRoute("step1");
    window.scrollTo(0, 0);
  };

  const openHistoryPage = async () => {
    setRoute("history");
    window.scrollTo(0, 0);
    setHistoryLoading(true);
    await syncDeviceSnapshot();
    setHistoryLoading(false);
  };

  const handleAnalyze = async () => {
    if (!audioFile && !selectedOnlineTrack) {
      setUploadErr("请选择本地音频文件，或从在线搜索结果中选定一首曲目。");
      return;
    }
    setAnalyzing(true);
    setUploadErr("");
    try {
      const created = selectedOnlineTrack
        ? await importOnlineTrack(selectedOnlineTrack.source, selectedOnlineTrack.track_id, lrcFile)
        : await uploadTrack(audioFile as File, lrcFile);
      setCurrentJob(created);
      setTitleInput(created.title || "");
      setArtistInput(created.artist || "");
      setBpmInput(String(created.bpm));
      setLrcDraft(created.lrc_text || "");
      setLrcSaveMsg("");
      setSelectedThemeId(null);
      setShotCount(16);
      setAspectRatio("16:9");
      setSubtitleTheme("dark");
      setRoute("step2");
      window.scrollTo(0, 0);
    } catch (e) {
      setUploadErr((e as Error).message);
    } finally {
      setAnalyzing(false);
    }
  };

  const handleSaveLrcDraft = async () => {
    if (!currentJob) return;
    setLrcSaving(true);
    setLrcSaveMsg("");
    setConfigErr("");
    try {
      const updated = await updateJobLyrics(currentJob.job_id, lrcDraft);
      setCurrentJob(updated);
      setLrcDraft(updated.lrc_text || "");
      setLrcSaveMsg(`已保存（${updated.lyrics.length} 句）`);
    } catch (e) {
      setConfigErr((e as Error).message);
    } finally {
      setLrcSaving(false);
    }
  };

  const handleSubmitQueue = async () => {
    if (!currentJob || !selectedThemeId) return;
    setSubmitting(true);
    setConfigErr("");
    try {
      const queued = await submitRenderJob(currentJob.job_id, {
        theme_id: selectedThemeId,
        shot_count: shotCount,
        aspect_ratio: aspectRatio,
        subtitle_theme: subtitleTheme,
        title: titleInput.trim(),
        artist: artistInput.trim(),
        bpm_override: parseFloat(bpmInput) || null,
        lrc_text: lrcDraft !== (currentJob.lrc_text || "") ? lrcDraft : undefined,
        ...(selectedThemeId === "custom" ? { custom_theme: { ...customTheme, subtitle_theme: subtitleTheme } } : {}),
      });
      setCurrentJob(queued);
      setActiveJob(queued);
      setRoute("step3");
      window.scrollTo(0, 0);
      syncDeviceSnapshot();
    } catch (e) {
      setConfigErr((e as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  const wizardStepNum = route === "step1" ? 1 : route === "step2" ? 2 : route === "step3" ? 3 : 0;

  return (
    <>
      <a className="skip-link" href="#main-content">跳至主内容</a>

      {/* Clean Minimal Brutalist Top Navbar */}
      <header className="navbar">
        <div className="navbar-inner">
          <button
            type="button"
            className="brand-btn"
            onClick={() => { setRoute("home"); window.scrollTo(0, 0); }}
          >
            <span className="brand-mark" aria-hidden="true" />
            <span>PIXEL MV STUDIO</span>
          </button>

          <div className="nav-actions">
            {route !== "home" && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => { setRoute("home"); window.scrollTo(0, 0); }}
              >
                首页
              </button>
            )}
            <button type="button" className="btn btn-sm btn-black" onClick={openHistoryPage}>
              <HistoryIcon size={16} />
              <span>任务记录</span>
            </button>
          </div>
        </div>
      </header>

      {/* Non-intrusive global background render bar (visible when away from Step 3) */}
      {activeJob && ACTIVE_STATUSES.has(activeJob.status) && !(route === "step3" && currentJob?.job_id === activeJob.job_id) && (
        <div className="global-bg-bar" role="status" aria-live="polite">
          <div className="global-bg-inner">
            <span>
              后台任务运行中：《{activeJob.title}》 · {activeJob.stage} ({activeJob.progress}%)
            </span>
            <button
              type="button"
              className="btn btn-sm btn-yellow"
              onClick={() => openJobDetail(activeJob)}
            >
              查看进度
            </button>
          </div>
        </div>
      )}

      <main id="main-content">
        {route === "home" && (
          <HomePage
            activeJob={activeJob}
            onStart={goStartNew}
            onOpenActiveJob={() => activeJob && openJobDetail(activeJob)}
            onOpenHistory={openHistoryPage}
          />
        )}

        {route !== "home" && (
          <div className="page-container">
            {health && !health.llm_harness_enabled && (
              <div className="banner banner-error" role="alert">
                未配置 LLM_API_KEY：本系统所有主题与像素镜头均由 AI 自主构思生成，请在后端 .env 中配置 LLM_API_KEY。
              </div>
            )}

            {wizardStepNum > 0 && (
              <nav className="wizard-progress" aria-label="制作步骤进度">
                {WIZARD_STEPS.map((st) => {
                  const cls =
                    st.id === wizardStepNum
                      ? "wiz-step is-active"
                      : st.id < wizardStepNum
                      ? "wiz-step is-done"
                      : "wiz-step";
                  return (
                    <div key={st.id} className={cls} aria-current={st.id === wizardStepNum ? "step" : undefined}>
                      <span className="wiz-num">0{st.id}</span>
                      <span>{st.label}</span>
                    </div>
                  );
                })}
              </nav>
            )}

            {route === "step1" && (
              <StepUploadPage
                health={health}
                audioFile={audioFile}
                lrcFile={lrcFile}
                selectedOnlineTrack={selectedOnlineTrack}
                analyzing={analyzing}
                errorMsg={uploadErr}
                hasActiveJob={Boolean(activeJob && ACTIVE_STATUSES.has(activeJob.status))}
                onSelectAudio={setAudioFile}
                onSelectLrc={setLrcFile}
                onSelectOnlineTrack={setSelectedOnlineTrack}
                onBackHome={() => { setRoute("home"); window.scrollTo(0, 0); }}
                onNextAnalyze={handleAnalyze}
                onGoActiveJob={() => activeJob && openJobDetail(activeJob)}
              />
            )}

            {route === "step2" && currentJob && (
              <StepConfigPage
                job={currentJob}
                titleInput={titleInput}
                artistInput={artistInput}
                bpmInput={bpmInput}
                lrcDraft={lrcDraft}
                lrcSaving={lrcSaving}
                lrcSaveMsg={lrcSaveMsg}
                selectedThemeId={selectedThemeId}
                shotCount={shotCount}
                aspectRatio={aspectRatio}
                subtitleTheme={subtitleTheme}
                customTheme={customTheme}
                submitting={submitting}
                errorMsg={configErr}
                onChangeTitle={setTitleInput}
                onChangeArtist={setArtistInput}
                onChangeBpm={setBpmInput}
                onChangeLrcDraft={(v) => { setLrcDraft(v); setLrcSaveMsg(""); }}
                onSaveLrcDraft={handleSaveLrcDraft}
                onSelectTheme={(id, defSub) => {
                  setSelectedThemeId(id);
                  if (defSub) setSubtitleTheme(defSub);
                }}
                onChangeShotCount={setShotCount}
                onChangeAspect={setAspectRatio}
                onChangeSubTheme={setSubtitleTheme}
                onChangeCustom={setCustomTheme}
                onPrevStep={() => { setRoute("step1"); window.scrollTo(0, 0); }}
                onSubmitQueue={handleSubmitQueue}
              />
            )}

            {route === "step3" && currentJob && (
              <StepResultPage
                job={currentJob}
                onBackHome={() => { setRoute("home"); window.scrollTo(0, 0); }}
                onStartNew={goStartNew}
                onOpenHistory={openHistoryPage}
              />
            )}

            {route === "history" && (
              <HistoryPage
                loading={historyLoading}
                jobs={historyJobs}
                onBackHome={() => { setRoute("home"); window.scrollTo(0, 0); }}
                onStartNew={goStartNew}
                onOpenJob={openJobDetail}
              />
            )}
          </div>
        )}
      </main>

      {/* Auto-completion callback notification toast */}
      {completedToast && (
        <aside className="callback-toast" role="alert" aria-live="assertive">
          <div className="callback-toast-head">
            <span className={`stamp ${completedToast.status === "completed" ? "stamp-green" : "stamp-red"}`}>
              {completedToast.status === "completed" ? "VIDEO READY // 自动回调" : "TASK FAILED"}
            </span>
            <button
              type="button"
              className="btn btn-sm"
              aria-label="关闭通知"
              onClick={() => setCompletedToast(null)}
            >
              <CloseIcon size={14} />
            </button>
          </div>
          <h3 className="callback-toast-title">
            {completedToast.status === "completed"
              ? `《${completedToast.title}》像素 MV 已生成完成`
              : `《${completedToast.title}》生成失败`}
          </h3>
          <button
            type="button"
            className="btn btn-black"
            onClick={() => {
              const targetId = completedToast.job_id;
              setCompletedToast(null);
              openJobDetail(targetId);
            }}
          >
            {completedToast.status === "completed" ? "立即播放与下载 →" : "查看详情 →"}
          </button>
        </aside>
      )}
    </>
  );
}

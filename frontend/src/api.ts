import type {
  AspectRatio,
  CustomThemeConfig,
  HealthInfo,
  JobRecord,
  OnlineMusicSearchResponse,
  ShotPreset,
  SubtitleTheme,
} from "./types";

const DEVICE_STORAGE_KEY = "pixel_mv_device_id_v1";

export function getOrCreateDeviceId(): string {
  let id = localStorage.getItem(DEVICE_STORAGE_KEY);
  if (!id || !/^[a-zA-Z0-9_-]{8,64}$/.test(id)) {
    const arr = new Uint8Array(12);
    crypto.getRandomValues(arr);
    id = "dev_" + Array.from(arr, (b) => b.toString(16).padStart(2, "0")).join("");
    localStorage.setItem(DEVICE_STORAGE_KEY, id);
  }
  return id;
}

export const DEVICE_ID = getOrCreateDeviceId();

export const ACTIVE_STATUSES = new Set(["queued", "generating", "rendering", "verifying"]);

export function withDeviceParam(url: string | null | undefined): string {
  if (!url) return "";
  const sep = url.includes("?") ? "&" : "?";
  return `${url}${sep}device_id=${encodeURIComponent(DEVICE_ID)}`;
}

async function apiJson<T>(url: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers || {});
  headers.set("X-Device-Id", DEVICE_ID);
  const res = await fetch(url, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error((data as { detail?: string }).detail || `HTTP ${res.status}`);
  }
  return data as T;
}

export function fetchHealth(): Promise<HealthInfo> {
  return fetch("/api/health").then((r) => {
    if (!r.ok) throw new Error("OFFLINE");
    return r.json();
  });
}

export function fetchDeviceJobs(): Promise<{ jobs: JobRecord[] }> {
  return apiJson<{ jobs: JobRecord[] }>("/api/jobs");
}

export function fetchJob(jobId: string): Promise<JobRecord> {
  return apiJson<JobRecord>(`/api/jobs/${jobId}`);
}

export function uploadTrack(audio: File, lrc: File | null): Promise<JobRecord> {
  const fd = new FormData();
  fd.append("audio", audio);
  if (lrc) {
    fd.append("lrc", lrc);
  }
  return apiJson<JobRecord>("/api/jobs/upload", { method: "POST", body: fd });
}

export function searchOnlineMusic(q: string, source = "all"): Promise<OnlineMusicSearchResponse> {
  const qs = new URLSearchParams({ q, source, limit: "10" });
  return apiJson<OnlineMusicSearchResponse>(`/api/music/search?${qs.toString()}`);
}

export function importOnlineTrack(source: string, trackId: string, lrc: File | null): Promise<JobRecord> {
  const fd = new FormData();
  fd.append("source", source);
  fd.append("track_id", trackId);
  if (lrc) {
    fd.append("lrc", lrc);
  }
  return apiJson<JobRecord>("/api/jobs/import-online", { method: "POST", body: fd });
}

export function updateJobLyrics(jobId: string, lrcText: string): Promise<JobRecord> {
  return apiJson<JobRecord>(`/api/jobs/${jobId}/lyrics`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lrc_text: lrcText }),
  });
}

export interface SubmitRenderPayload {
  theme_id: string;
  shot_count: ShotPreset;
  aspect_ratio: AspectRatio;
  subtitle_theme: SubtitleTheme;
  title: string;
  artist: string;
  bpm_override: number | null;
  custom_theme?: CustomThemeConfig;
  crf?: number;
  lrc_text?: string;
}

export function submitRenderJob(jobId: string, payload: SubmitRenderPayload): Promise<JobRecord> {
  return apiJson<JobRecord>(`/api/jobs/${jobId}/submit`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function formatSec(sec: number): string {
  const s = Math.max(0, Number(sec || 0));
  const m = Math.floor(s / 60);
  const r = (s % 60).toFixed(1).padStart(4, "0");
  return `${m}:${r}`;
}

export function formatRemainingTtl(expiresAt?: number): string {
  if (!expiresAt) return "成片保留 2 小时";
  const rem = Math.max(0, Math.round(expiresAt - Date.now() / 1000));
  if (rem <= 0) return "已到期清理";
  const mins = Math.floor(rem / 60);
  return `剩余保留约 ${mins} 分钟`;
}

export type AspectRatio = "16:9" | "9:16" | "1:1";
export type SubtitleTheme = "dark" | "light";
export type ShotPreset = 16 | 24 | 32;

export type JobStatus =
  | "analyzed"
  | "queued"
  | "generating"
  | "rendering"
  | "verifying"
  | "completed"
  | "failed"
  | "expired";

export interface ThemeOption {
  id: string;
  name: string;
  tagline: string;
  visual_direction?: string;
  subtitle_theme: SubtitleTheme;
  swatches: string[];
  ai_generated?: boolean;
}

export interface CustomThemeConfig {
  name: string;
  prompt: string;
  sky_top: string;
  sky_mid: string;
  sky_bot: string;
  accent: string;
  accent2: string;
  subtitle_theme: SubtitleTheme;
}

export interface StoryboardShot {
  start: number;
  label: string;
  description?: string;
  transition: string;
}

export interface VerifyReport {
  passed: boolean;
  size_mb?: number;
  resolution?: string;
  fps?: string;
  streams?: { video: number; audio: number; subtitle: number };
  sync_delta_sec?: { v_vs_a: number; v_vs_src: number };
}

export interface JobRecord {
  job_id: string;
  device_id: string;
  status: JobStatus;
  progress: number;
  stage: string;
  created_at: number;
  expires_at: number;
  files_deleted: boolean;
  audio_filename: string;
  title: string;
  artist: string;
  duration: number;
  bpm: number;
  bpm_candidates: [number, number][];
  waveform?: number[];
  lyrics: { start: number; end: number; text: string }[];
  lyrics_source?: "manual" | "asr";
  asr_provider?: string | null;
  asr_model?: string | null;
  suggested_themes: ThemeOption[];
  theme_id: string | null;
  theme_name: string | null;
  shot_count: ShotPreset;
  aspect_ratio: AspectRatio;
  subtitle_theme: SubtitleTheme;
  storyboard: { shots: StoryboardShot[] } | null;
  video_url: string | null;
  verify_report: VerifyReport | null;
  queue_position: number;
  error: string | null;
}

export interface HealthInfo {
  ok: boolean;
  llm_harness_enabled: boolean;
  llm_model: string;
  asr_enabled: boolean;
  asr_provider?: string | null;
  asr_model?: string | null;
  limits: {
    max_upload_mb: number;
    max_duration_sec: number;
    max_concurrent_per_device: number;
    file_ttl_hours: number;
    queue_length: number;
  };
}

export interface DeviceEventPayload {
  job_id: string;
  title: string;
  status: JobStatus;
  progress: number;
  queue_position: number;
  stage: string;
  theme_name?: string | null;
  shot_count?: ShotPreset;
  aspect_ratio?: AspectRatio;
  video_url?: string | null;
  expires_at?: number;
  verify_report?: VerifyReport | null;
  storyboard?: { shots: StoryboardShot[] } | null;
  error?: string | null;
}

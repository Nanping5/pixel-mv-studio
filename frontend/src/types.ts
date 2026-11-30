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
  lrc_text?: string;
  lyrics_source?: "uploaded_lrc" | "cloud_asr" | "edited_lrc";
  asr_meta?: {
    model?: string;
    detected_language?: string;
    transcoded_for_asr?: boolean;
  } | null;
  audio_source?: {
    type?: "local_upload" | "online";
    source?: string;
    track_id?: string;
    audio_type?: string;
  } | null;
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

export interface OnlineMusicSourceInfo {
  id: string;
  name: string;
  type: string;
  ready: boolean;
  note: string;
}

export interface OnlineMusicTrack {
  source: string;
  source_label: string;
  track_id: string;
  title: string;
  artist: string;
  album?: string;
  duration: number;
  full_track_duration?: number;
  cover_url?: string;
  preview_url?: string | null;
  audio_type: string;
  audio_badge: string;
  license_note: string;
  attribution_url?: string;
  importable: boolean;
  unavailable_reason?: string | null;
}

export interface OnlineMusicSearchResponse {
  query: string;
  source: string;
  tracks: OnlineMusicTrack[];
  warnings: string[];
  sources: OnlineMusicSourceInfo[];
}

export interface HealthInfo {
  ok: boolean;
  llm_harness_enabled: boolean;
  llm_protocol?: number;
  llm_protocol_name?: string;
  llm_model: string;
  features?: {
    asr_enabled: boolean;
    asr_ready: boolean;
    asr_model: string | null;
    asr_max_file_mb: number;
    online_music_enabled: boolean;
    online_music_sources: OnlineMusicSourceInfo[];
  };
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

export type AccentName = 'pink' | 'cyan' | 'custom'
export type PerformanceMode = 'auto' | 'normal' | 'lite'
export type ThemeMode = 'Dark' | 'Light'

export interface Settings {
  language: string
  appearance_mode: string
  accent: AccentName | string
  accent_custom_hex: string
  performance_mode: PerformanceMode | string
  smooth_transitions: boolean
  scale_mode: string
  window_geometry: string
  pane_sashes: number[]
  songs_dir: string
  active_folder: string
  folders: string[]
  auto_watch_clipboard: boolean
  sound_enabled: boolean
  sound_volume: number
  show_grid: boolean
  show_flow: boolean
  show_numbers: boolean
  show_spacing: boolean
  show_ghost?: boolean
  snap_grid: number
  default_cs: number
  last_export_timestamp_ms: number | null
  last_export_osu_path: string
  export_force_new_combo: boolean
  skins_dir: string
  selected_skin: string
  use_skin_combo_colors: boolean
  [key: string]: unknown
}

export interface Pattern {
  id: string
  title: string
  folder?: string
  tags: string[]
  bpm: number | null
  cs?: number
  source_map?: string
  notes?: string
  hit_objects: string
  before_hit_objects?: string
  screenshot_filename?: string | null
  fingerprint?: string
  created_at?: string
  updated_at?: string
  [key: string]: unknown
}

export interface SystemInfo {
  is_low_spec: boolean
  cpu_threads: number
  ram_gb: number | null
}

export interface LocaleCatalog {
  [key: string]: string
}

export interface BootstrapData {
  app_version: string
  settings: Settings
  patterns: Pattern[]
  folders: string[]
  locales: Record<string, LocaleCatalog>
  system_info: SystemInfo
  presets: Preset[]
}

export interface ApiEnvelope<T> {
  ok: boolean
  data?: T
  error?: string
  message?: string
}

/* ---------- Custom Skin from osu!/Skins ---------- */

export interface SkinInfo {
  name: string
  path: string
  has_skin_ini: boolean
  has_hitcircle: boolean
}

export interface SkinsInfo {
  skins_dir: string
  auto_detected: boolean
  skins: SkinInfo[]
}

export interface SkinIni {
  hitcircle_overlay_above_number: boolean
  combo_colors: string[]
  hitcircle_prefix: string
  hitcircle_overlap: number
}

export interface SkinAssets {
  hitcircle: string | null
  hitcircleoverlay: string | null
  approachcircle: string | null
  digits: Record<string, string | null>
}

/** 1x logical size of a combo digit sprite, measured before any Lite downscale. */
export interface SkinDigitMeta {
  logical_w: number
  logical_h: number
  is_2x: boolean
}

export interface LoadedSkinData {
  name: string
  path: string
  ini: SkinIni
  assets: SkinAssets
  is_hd_mode: boolean
  /** Digit logical sizes keyed by "0".."9"; optional for older payloads. */
  digit_meta?: Record<string, SkinDigitMeta>
}

export interface PatternStats {
  count: number
  circles: number
  sliders: number
  spinners: number
  start_ms: number
  end_ms: number
  duration_ms: number
  avg_spacing: number
  min_spacing: number
  max_spacing: number
  slider_ratio: number
  rhythm: string
  avg_angle?: number
  density?: number
  archetype: string
  suggested_tags: string[]
  fingerprint: string
  errors: string[]
}

export interface Preset {
  id: string
  title: string
  category: string
  subcategory?: string
  bpm?: number | null
  tags?: string[]
  license?: string
  notes?: string
  hit_objects: string
  before_hit_objects?: string
  source_map?: string
  fingerprint?: string
}

export interface BeatmapEntry {
  path: string
  title: string
  artist: string
  creator: string
  version: string
  mode: number
  folder: string
  display_name: string
  search_blob: string
}

export interface OverlapIssue {
  time?: number
  severity: string
  message: string
}

export interface LoadedOsuMeta {
  path: string
  content: string
  source_map: string
  title: string
  artist: string
  creator: string
  version: string
  bpm: number | null
  cs: number
  object_count: number
  start_ms: number
  end_ms: number
  hit_objects: string
  errors: string[]
}

export interface CreatePatternPayload {
  title: string
  hit_objects: string
  bpm?: number | null
  cs?: number
  tags?: string[]
  folder?: string
  source_map?: string
  notes?: string
  before_hit_objects?: string
}

export interface ToastAction {
  label: string
  onClick: () => void
}

export interface ToastItem {
  id: number
  message: string
  level: 'info' | 'ok' | 'warn' | 'error'
  action?: ToastAction
}

export interface ClipboardPayload {
  id: string
  kind: 'hitobjects' | 'editor_timestamp' | 'timestamp_detected' | 'empty' | string
  count: number
  hit_objects: string
  text: string
  lines?: string[]
  note?: string
  start_ms?: number
  timestamp_ms?: number
  formatted?: string
  sequence?: number
  rejected_count?: number
}

export interface ClipboardPollResult {
  enabled: boolean
  detected: string | null
  clipboard: string
  payload: ClipboardPayload | null
}

/* ---------- Client-side hit object model (mirrors osu_parser.py) ---------- */

export type ObjectKind = 'circle' | 'slider' | 'spinner'

export interface SliderData {
  curve_type: string
  anchors: [number, number][]
  slides: number
  length: number
}

export interface HitObject {
  raw: string
  x: number
  y: number
  time: number
  obj_type: number
  hit_sound: number
  rest: string[]
  kind: ObjectKind
  is_new_combo: boolean
}

export interface PairMetrics {
  distance: number
  angle: number
  dt: number
}

export interface CanvasPrefs {
  show_grid: boolean
  show_flow: boolean
  show_numbers: boolean
  show_spacing: boolean
  show_ghost: boolean
  snap_grid: number
}

export interface CanvasHandle {
  getRaw: () => string
  commitObjects: (raw: string, recordUndo?: boolean) => void
  undo: () => void
  redo: () => void
  togglePlay: () => void
  stopPlayback: () => void
  deleteSelected: () => void
  setPreview: (raw: string | null) => void
  setCs: (cs: number) => void
  setOverlapTimes: (times: number[]) => void
}

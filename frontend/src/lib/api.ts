import type {
  ApiEnvelope,
  BeatmapEntry,
  BootstrapData,
  LoadedSkinData,
  OverlapIssue,
  Pattern,
  Preset,
  Settings,
  SkinsInfo,
} from '../types'
import viCatalog from '../../../locales/vi.json'
import enCatalog from '../../../locales/en.json'

type JsonRecord = Record<string, unknown>

interface PywebviewBridge {
  api: Record<string, (payload?: JsonRecord) => Promise<unknown>>
}

declare global {
  interface Window {
    pywebview?: PywebviewBridge
  }
}

type BridgeMode = 'webview' | 'mock'

let modePromise: Promise<BridgeMode> | null = null

function detectBridgeMode(): Promise<BridgeMode> {
  if (modePromise) return modePromise
  modePromise = new Promise<BridgeMode>((resolve) => {
    if (window.pywebview && window.pywebview.api) {
      resolve('webview')
      return
    }
    let settled = false
    const finish = (mode: BridgeMode) => {
      if (settled) return
      settled = true
      window.removeEventListener('pywebviewready', onReady)
      resolve(mode)
    }
    const onReady = () => finish(window.pywebview && window.pywebview.api ? 'webview' : 'mock')
    window.addEventListener('pywebviewready', onReady)
    const isHttp = window.location.protocol === 'http:' || window.location.protocol === 'https:'
    // In a plain browser (Vite dev/preview without pywebview) fall back to the mock backend quickly.
    window.setTimeout(() => finish('mock'), isHttp ? 900 : 2600)
  })
  return modePromise
}

export async function isWebviewBridge(): Promise<boolean> {
  return (await detectBridgeMode()) === 'webview'
}

/** Error thrown by callApi; `code` carries machine-readable codes such as SKIN_NOT_FOUND. */
export class ApiError extends Error {
  code?: string

  constructor(message: string, code?: string) {
    super(message)
    this.name = 'ApiError'
    this.code = code
  }
}

export function apiErrorCode(err: unknown): string {
  if (!err || typeof err !== 'object') return ''
  const code = (err as { code?: unknown }).code
  return typeof code === 'string' ? code : ''
}

/** Call a Python bridge method and unwrap the `{ok, data | error}` envelope. */
export async function callApi<T>(method: string, payload: JsonRecord = {}): Promise<T> {
  const mode = await detectBridgeMode()
  if (mode === 'mock') return mockCall<T>(method, payload)
  const api = window.pywebview?.api
  if (!api || typeof api[method] !== 'function') {
    throw new Error(`Bridge method not available: ${method}`)
  }
  const raw = (await api[method](payload)) as ApiEnvelope<T> | T | null
  if (raw && typeof raw === 'object' && 'ok' in (raw as JsonRecord)) {
    const env = raw as ApiEnvelope<T>
    if (!env.ok) {
      const message = env.message || env.error || `API error in ${method}`
      const code = env.message ? env.error : undefined
      throw new ApiError(message, code)
    }
    return env.data as T
  }
  return raw as T
}

/* ====================================================================== */
/* Mock backend – only used when the UI is opened in a normal browser.    */
/* ====================================================================== */

const MOCK_PATTERNS_KEY = 'ospm_mock_patterns_v3'
const MOCK_SETTINGS_KEY = 'ospm_mock_settings_v3'

const MOCK_DEFAULT_SETTINGS: Settings = {
  language: 'vi',
  appearance_mode: 'Dark',
  accent: 'pink',
  accent_custom_hex: '',
  performance_mode: 'auto',
  smooth_transitions: true,
  scale_mode: 'auto',
  window_geometry: '',
  pane_sashes: [320, 1180],
  songs_dir: '',
  active_folder: '__all__',
  folders: ['Formations', 'Jumps', 'Streams & Rhythm', 'Sliders', 'Reference'],
  auto_watch_clipboard: false,
  sound_enabled: true,
  sound_volume: 0.7,
  show_grid: true,
  show_flow: true,
  show_numbers: true,
  show_spacing: false,
  show_ghost: false,
  snap_grid: 16,
  default_cs: 4.0,
  last_export_timestamp_ms: null,
  last_export_osu_path: '',
  export_force_new_combo: true,
  skins_dir: '',
  selected_skin: '',
  use_skin_combo_colors: true,
}

function mockSkinsInfo(): SkinsInfo {
  const settings = loadMockSettings()
  return {
    skins_dir: String(settings.skins_dir || ''),
    auto_detected: false,
    skins: [],
  }
}

function makeMockStream(): string {
  const lines: string[] = []
  const bpm = 180
  const step = Math.round(60000 / bpm / 4)
  for (let i = 0; i < 12; i += 1) {
    const angle = (i / 12) * Math.PI * 2
    const x = Math.round(256 + Math.cos(angle) * 84)
    const y = Math.round(192 + Math.sin(angle) * 84)
    const type = i === 0 || i === 6 ? 5 : 1
    lines.push(`${x},${y},${1000 + i * step},${type},0,0:0:0:0:`)
  }
  return lines.join('\n')
}

function makeMockJump(): string {
  const pts: [number, number][] = [
    [96, 96],
    [416, 288],
    [256, 80],
    [120, 320],
    [392, 112],
    [288, 304],
  ]
  return pts.map(([x, y], i) => `${x},${y},${2000 + i * 300},${i === 0 ? 5 : 1},0,0:0:0:0:`).join('\n')
}

function makeMockSlider(): string {
  const lines: string[] = []
  lines.push('128,192,3000,2,0,B|256:96|384:192|384:288,1,280')
  lines.push('384,288,3900,1,0,0:0:0:0:')
  lines.push('256,192,4400,2,8,B|128:288|192:96,2,240')
  return lines.join('\n')
}

function defaultMockPatterns(): Pattern[] {
  const now = new Date().toISOString().slice(0, 16).replace('T', ' ')
  return [
    {
      id: 'mock_stream',
      title: 'Mock 180BPM Stream',
      folder: 'Streams & Rhythm',
      tags: ['stream', '1/4', 'flow'],
      bpm: 180,
      cs: 4,
      source_map: '',
      notes: 'Mock stream pattern for browser development.',
      hit_objects: makeMockStream(),
      screenshot_filename: null,
      created_at: now,
      updated_at: now,
    },
    {
      id: 'mock_jump',
      title: 'Mock Jump Aim',
      folder: 'Jumps',
      tags: ['jump', 'aim'],
      bpm: 200,
      cs: 4,
      source_map: '',
      notes: 'Mock jump pattern for browser development.',
      hit_objects: makeMockJump(),
      screenshot_filename: null,
      created_at: now,
      updated_at: now,
    },
    {
      id: 'mock_slider',
      title: 'Mock Slider Flow',
      folder: 'Sliders',
      tags: ['slider', 'tech'],
      bpm: 160,
      cs: 4,
      source_map: '',
      notes: 'Mock slider pattern for browser development.',
      hit_objects: makeMockSlider(),
      screenshot_filename: null,
      created_at: now,
      updated_at: now,
    },
  ]
}

function loadMockPatterns(): Pattern[] {
  try {
    const raw = localStorage.getItem(MOCK_PATTERNS_KEY)
    if (raw) return JSON.parse(raw) as Pattern[]
  } catch {
    // ignore
  }
  const seed = defaultMockPatterns()
  saveMockPatterns(seed)
  return seed
}

function saveMockPatterns(patterns: Pattern[]): void {
  try {
    localStorage.setItem(MOCK_PATTERNS_KEY, JSON.stringify(patterns))
  } catch {
    // ignore
  }
}

function loadMockSettings(): Settings {
  try {
    const raw = localStorage.getItem(MOCK_SETTINGS_KEY)
    if (raw) return { ...MOCK_DEFAULT_SETTINGS, ...(JSON.parse(raw) as JsonRecord) }
  } catch {
    // ignore
  }
  return { ...MOCK_DEFAULT_SETTINGS }
}

function saveMockSettings(settings: Settings): void {
  try {
    localStorage.setItem(MOCK_SETTINGS_KEY, JSON.stringify(settings))
  } catch {
    // ignore
  }
}

function mockPresets(): Preset[] {
  return [
    {
      id: 'mock_preset_blanket',
      title: 'Blanket Combos',
      category: 'Formations',
      subcategory: 'Creative',
      bpm: 180,
      tags: ['formation', 'blanket', 'slider'],
      notes: 'Circle ôm sát phần cong của slider.',
      hit_objects: makeMockSlider(),
    },
    {
      id: 'mock_preset_stream',
      title: 'Clean 1/4 Stream',
      category: 'Streams & Rhythm',
      bpm: 180,
      tags: ['stream', '1/4'],
      notes: 'Vòng tròn stream đều tay.',
      hit_objects: makeMockStream(),
    },
    {
      id: 'mock_preset_jump',
      title: 'Wide Jumps',
      category: 'Jumps',
      bpm: 200,
      tags: ['jump', 'aim'],
      notes: 'Jump khoảng cách rộng.',
      hit_objects: makeMockJump(),
    },
  ]
}

function mockDecodeImage(dataUrl: string): string | null {
  return dataUrl || null
}

const mockImages = new Map<string, string>()

async function mockCall<T>(method: string, payload: JsonRecord): Promise<T> {
  const asT = (value: unknown) => value as T
  const patterns = loadMockPatterns()
  const settings = loadMockSettings()

  switch (method) {
    case 'get_bootstrap': {
      const data: BootstrapData = {
        app_version: '3.0.0-mock',
        settings,
        patterns,
        folders: settings.folders,
        locales: { vi: viCatalog, en: enCatalog },
        system_info: { is_low_spec: false, cpu_threads: navigator.hardwareConcurrency || 8, ram_gb: 16 },
        presets: mockPresets(),
      }
      return asT(data)
    }
    case 'save_settings': {
      const next = { ...MOCK_DEFAULT_SETTINGS, ...settings, ...((payload.settings as JsonRecord) || payload) } as Settings
      saveMockSettings(next)
      return asT(next)
    }
    case 'save_patterns': {
      const next = (payload.patterns as Pattern[]) || []
      saveMockPatterns(next)
      return asT(next)
    }
    case 'create_pattern': {
      const now = new Date().toISOString().slice(0, 16).replace('T', ' ')
      const record: Pattern = {
        id: `mock_${Date.now().toString(36)}_${Math.floor(Math.random() * 1e4).toString(36)}`,
        title: String(payload.title || 'New Pattern'),
        folder: String(payload.folder || ''),
        tags: (payload.tags as string[]) || [],
        bpm: (payload.bpm as number | null) ?? null,
        cs: Number(payload.cs ?? 4),
        source_map: String(payload.source_map || ''),
        notes: String(payload.notes || ''),
        hit_objects: String(payload.hit_objects || ''),
        before_hit_objects: String(payload.before_hit_objects || ''),
        screenshot_filename: null,
        created_at: now,
        updated_at: now,
      }
      const next = [record, ...patterns]
      saveMockPatterns(next)
      return asT({ pattern: record, duplicate_of: '', patterns: next })
    }
    case 'delete_pattern': {
      const next = patterns.filter((p) => p.id !== payload.id)
      saveMockPatterns(next)
      return asT({ patterns: next, deleted_id: payload.id })
    }
    case 'duplicate_pattern': {
      const target = patterns.find((p) => p.id === payload.id)
      if (!target) throw new Error('Pattern not found.')
      const copy: Pattern = {
        ...target,
        id: `mock_${Date.now().toString(36)}`,
        title: `${target.title} (Copy)`,
      }
      const next = [copy, ...patterns]
      saveMockPatterns(next)
      return asT({ pattern: copy, patterns: next })
    }
    case 'list_presets':
      return asT(mockPresets())
    case 'seed_presets': {
      const ids = (payload.ids as string[]) || null
      const presets = mockPresets().filter((p) => !ids || ids.includes(p.id))
      const now = new Date().toISOString().slice(0, 16).replace('T', ' ')
      const existing = new Set(patterns.map((p) => p.id))
      const fresh: Pattern[] = presets
        .filter((p) => !existing.has(p.id))
        .map((p) => ({
          id: p.id,
          title: p.title,
          folder: p.category,
          tags: p.tags || [],
          bpm: p.bpm ?? null,
          cs: 4,
          source_map: '',
          notes: p.notes || '',
          hit_objects: p.hit_objects,
          screenshot_filename: null,
          created_at: now,
          updated_at: now,
        }))
      const next = [...fresh, ...patterns]
      if (fresh.length) saveMockPatterns(next)
      return asT({ patterns: next, added: fresh.length })
    }
    case 'analyze_pattern': {
      const raw = String(payload.hit_objects || '')
      const lines = raw.split(/\r?\n/).filter((l) => l.trim() && !l.trim().startsWith('//'))
      const objs = lines
        .map((l) => l.split(',').map((v) => v.trim()))
        .filter((p) => p.length >= 5 && p.slice(0, 5).every((v) => Number.isFinite(Number(v))))
        .map((p) => ({ x: Number(p[0]), y: Number(p[1]), time: Number(p[2]), type: Number(p[3]) }))
        .sort((a, b) => a.time - b.time)
      const circles = objs.filter((o) => !(o.type & 2) && !(o.type & 8)).length
      const sliders = objs.filter((o) => Boolean(o.type & 2)).length
      const spinners = objs.filter((o) => Boolean(o.type & 8)).length
      const spacings: number[] = []
      let dts = 0
      for (let i = 1; i < objs.length; i += 1) {
        spacings.push(Math.hypot(objs[i].x - objs[i - 1].x, objs[i].y - objs[i - 1].y))
        dts += objs[i].time - objs[i - 1].time
      }
      const avg = spacings.length ? spacings.reduce((a, b) => a + b, 0) / spacings.length : 0
      const bpm = Number(payload.bpm) || 0
      const start = objs[0]?.time ?? 0
      const end = objs[objs.length - 1]?.time ?? 0
      return asT({
        count: objs.length,
        circles,
        sliders,
        spinners,
        start_ms: start,
        end_ms: end,
        duration_ms: end - start,
        avg_spacing: Math.round(avg * 10) / 10,
        min_spacing: spacings.length ? Math.round(Math.min(...spacings) * 10) / 10 : 0,
        max_spacing: spacings.length ? Math.round(Math.max(...spacings) * 10) / 10 : 0,
        slider_ratio: objs.length ? Math.round((sliders / objs.length) * 100) / 100 : 0,
        rhythm: bpm > 0 && dts ? '1/4' : 'unknown',
        avg_angle: 0,
        density: end > start ? Math.round((objs.length / ((end - start) / 1000)) * 100) / 100 : objs.length,
        archetype: sliders > circles ? 'slider-heavy' : avg >= 130 ? 'jump' : 'stream',
        suggested_tags: avg >= 130 ? ['jump', 'aim'] : ['stream', 'flow'],
        fingerprint: `mock-${objs.length}-${start}`,
        errors: [],
      })
    }
    case 'apply_transform': {
      const raw = String(payload.hit_objects || '')
      const lines = raw.split(/\r?\n/).filter((l) => l.trim())
      const shiftX = Number(payload.shift_x) || 0
      const shiftY = Number(payload.shift_y) || 0
      const out = lines.map((line) => {
        const parts = line.split(',')
        if (parts.length < 5) return line
        let x = Number(parts[0]) + shiftX
        let y = Number(parts[1]) + shiftY
        if (payload.flip_h) x = 512 - x
        if (payload.flip_v) y = 384 - y
        parts[0] = String(Math.round(x))
        parts[1] = String(Math.round(y))
        return parts.join(',')
      })
      return asT({ hit_objects: out.join('\n'), warnings: lines.length ? [] : ['No hit objects'] })
    }
    case 'detect_songs_dir':
      return asT('')
    case 'scan_songs':
      return asT([] as BeatmapEntry[])
    case 'pick_osu_file':
    case 'pick_open_file':
    case 'pick_folder':
    case 'pick_save_path':
      return asT('')
    case 'load_osu_file':
      throw new Error('Mock mode: .osu loading requires the Python backend.')
    case 'extract_range':
    case 'extract_clipboard':
    case 'check_overlaps':
      return asT({ hit_objects: '', count: 0, issues: [] as OverlapIssue[], times: [] })
    case 'inject_to_beatmap':
      throw new Error('Mock mode: injection requires the Python backend.')
    case 'import_patterns': {
      const fileInput = document.createElement('input')
      fileInput.type = 'file'
      fileInput.accept = payload.kind === 'osupack' ? '.osupack,.zip' : '.json'
      const text = await new Promise<string>((resolve) => {
        fileInput.onchange = () => {
          const file = fileInput.files && fileInput.files[0]
          if (!file) {
            resolve('')
            return
          }
          file.text().then(resolve).catch(() => resolve(''))
        }
        fileInput.click()
      })
      if (!text) return asT({ patterns, added: 0, skipped: 0 })
      const parsed = JSON.parse(text) as Pattern[] | { patterns?: Pattern[] }
      const incoming = Array.isArray(parsed) ? parsed : parsed.patterns || []
      let added = 0
      const next = [...patterns]
      for (const rec of incoming) {
        if (!rec || !rec.hit_objects) continue
        next.unshift({ ...rec, id: rec.id || `mock_imp_${Math.random().toString(36).slice(2, 8)}` })
        added += 1
      }
      saveMockPatterns(next)
      return asT({ patterns: next, added, skipped: incoming.length - added })
    }
    case 'export_patterns':
    case 'export_html': {
      const fmt = String(payload.format || 'json')
      const list = (payload.patterns as Pattern[]) || patterns
      const name = `patterns-export.${fmt === 'osupack' ? 'osupack' : fmt === 'html' ? 'html' : fmt === 'txt' ? 'txt' : 'json'}`
      if (fmt === 'html' || fmt === 'txt') {
        const blob = new Blob([fmt === 'txt' ? list.map((p) => p.hit_objects).join('\n\n') : `<pre>${JSON.stringify(list, null, 2)}</pre>`], {
          type: fmt === 'html' ? 'text/html' : 'text/plain',
        })
        const url = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url
        a.download = name
        a.click()
        URL.revokeObjectURL(url)
      } else {
        const blob = new Blob([JSON.stringify(list, null, 2)], { type: 'application/json' })
        const url = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url
        a.download = name
        a.click()
        URL.revokeObjectURL(url)
      }
      return asT({ path: name, count: list.length })
    }
    case 'pick_image': {
      const fileInput = document.createElement('input')
      fileInput.type = 'file'
      fileInput.accept = 'image/*'
      const dataUrl = await new Promise<string>((resolve) => {
        fileInput.onchange = () => {
          const file = fileInput.files && fileInput.files[0]
          if (!file) {
            resolve('')
            return
          }
          const reader = new FileReader()
          reader.onload = () => resolve(String(reader.result || ''))
          reader.onerror = () => resolve('')
          reader.readAsDataURL(file)
        }
        fileInput.click()
      })
      if (!dataUrl) return asT(null)
      const filename = `mock_${Date.now().toString(36)}.png`
      mockImages.set(filename, dataUrl)
      return asT({ filename, data_url: dataUrl })
    }
    case 'paste_image':
      return asT(null)
    case 'open_image_data_url': {
      const fn = String(payload.filename || '')
      return asT(mockDecodeImage(mockImages.get(fn) || '') || '')
    }
    case 'delete_image':
      mockImages.delete(String(payload.filename || ''))
      return asT(true)
    case 'set_clipboard_watch': {
      const next = { ...settings, auto_watch_clipboard: Boolean(payload.enabled) }
      saveMockSettings(next)
      return asT(Boolean(payload.enabled))
    }
    case 'poll_clipboard':
      return asT({ enabled: Boolean(settings.auto_watch_clipboard), detected: null, clipboard: '', payload: null })
    case 'open_exported_file':
      return asT(false)
    case 'parse_timestamp': {
      const raw = String(payload.text || '').replace(/^\ufeff/, '').trim()
      if (!raw) return asT({ valid: false, ms: null, formatted: '' })
      let ms: number | null = null
      if (/^\d{4,}$/.test(raw)) {
        ms = Number(raw)
      } else {
        const m = /^(\d{1,3}):(\d{1,2})[:.](\d{1,3})$/.exec(raw)
        if (m && Number(m[2]) <= 59) {
          const frac = m[3]
          const millis = frac.length === 1 ? Number(frac) * 100 : frac.length === 2 ? Number(frac) * 10 : Number(frac)
          ms = Number(m[1]) * 60000 + Number(m[2]) * 1000 + millis
        }
      }
      if (ms == null || !Number.isFinite(ms)) return asT({ valid: false, ms: null, formatted: '' })
      const minutes = Math.floor(ms / 60000)
      const seconds = Math.floor((ms % 60000) / 1000)
      const millis = ms % 1000
      return asT({
        valid: true,
        ms,
        formatted: `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}:${String(millis).padStart(3, '0')}`,
      })
    }
    case 'check_osu_target': {
      const path = String(payload.path || '')
      const parts = path.split(/[\\/]/)
      return asT({ path, exists: false, backup_available: false, file_name: parts[parts.length - 1] || '' })
    }
    case 'preview_export_inject':
    case 'export_inject_osu':
    case 'undo_last_inject':
      throw new Error('Mock mode: timestamp export/inject requires the Python backend.')
    case 'get_skins_info':
      return asT(mockSkinsInfo())
    case 'pick_skins_dir':
      return asT(mockSkinsInfo())
    case 'rescan_skins':
      return asT(mockSkinsInfo())
    case 'load_skin': {
      const skinName = String(payload.skin_name || '')
      if (!skinName) return asT(null as LoadedSkinData | null)
      throw new ApiError(`Skin not found: ${skinName}`, 'SKIN_NOT_FOUND')
    }
    case 'get_app_paths':
      return asT({ app_dir: '', data_dir: '', images_dir: '', resources_dir: '', log_file: '' })
    case 'get_clipboard':
      try {
        return asT(await navigator.clipboard.readText())
      } catch {
        return asT('')
      }
    case 'set_clipboard_text':
      try {
        await navigator.clipboard.writeText(String(payload.text || ''))
        return asT(true)
      } catch {
        return asT(false)
      }
    case 'system_info':
      return asT({ is_low_spec: false, cpu_threads: navigator.hardwareConcurrency || 8, ram_gb: 16 })
    case 'get_locales':
      return asT({ vi: viCatalog, en: enCatalog })
    case 'get_versions':
      return asT({ app: '3.0.0-mock', python: 'mock', platform: navigator.platform })
    default:
      throw new Error(`Mock API does not implement '${method}'.`)
  }
}

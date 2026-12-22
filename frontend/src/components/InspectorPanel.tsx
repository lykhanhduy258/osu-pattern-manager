import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
  type RefObject,
} from 'react'
import type {
  CanvasHandle,
  CreatePatternPayload,
  Pattern,
  PatternStats,
  Settings,
} from '../types'
import { callApi } from '../lib/api'
import { useI18n } from '../lib/i18n'
import { clamp } from '../lib/osu'
import type { ConfirmState } from './Dialogs'
import {
  ExportInjectTab,
  type TimestampRequest,
} from './inspector/ExportInjectTab'
import { InjectTab, type ExtractedMeta } from './inspector/InjectTab'
import { RawTab } from './inspector/RawTab'
import { TransformTab } from './inspector/TransformTab'

type TabId = 'details' | 'transform' | 'inject' | 'export_inject' | 'raw'

export interface InspectorHandle {
  save: () => Promise<boolean>
  isDirty: () => boolean
}

interface DetailDraft {
  title: string
  folder: string
  bpm: string
  cs: string
  source_map: string
  tags: string
  notes: string
  screenshot_filename: string
  before_hit_objects: string
}

function draftFromPattern(p: Pattern): DetailDraft {
  return {
    title: String(p.title || ''),
    folder: String(p.folder || ''),
    bpm: p.bpm != null && Number.isFinite(Number(p.bpm)) ? String(p.bpm) : '',
    cs: p.cs != null && Number.isFinite(Number(p.cs)) ? String(p.cs) : '4',
    source_map: String(p.source_map || ''),
    tags: (p.tags || []).join(', '),
    notes: String(p.notes || ''),
    screenshot_filename: String(p.screenshot_filename || ''),
    before_hit_objects: String(p.before_hit_objects || ''),
  }
}

function draftKey(d: DetailDraft): string {
  return [
    d.title.trim(),
    d.folder,
    d.bpm.trim(),
    d.cs.trim(),
    d.source_map.trim(),
    d.tags
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
      .join(','),
    d.notes,
    d.screenshot_filename,
    d.before_hit_objects,
  ].join('\u0001')
}

interface InspectorPanelProps {
  pattern: Pattern | null
  workingRaw: string
  folders: string[]
  canvasRef: RefObject<CanvasHandle | null>
  songsDir: string
  onSongsDirPersist: (dir: string) => void
  onPatternSaved: (updated: Pattern) => Promise<boolean>
  onApplyMeta: (meta: ExtractedMeta) => void
  onCreatePattern: (payload: CreatePatternPayload) => Promise<Pattern | null>
  onDeletePattern: (id: string) => void
  onNotify: (message: string, level?: 'info' | 'ok' | 'warn' | 'error') => void
  onOpenLightbox: (dataUrl: string) => void
  onDirtyChange: (dirty: boolean) => void
  autoWatch: boolean
  onAutoWatchChange: (enabled: boolean) => void
  clipboardHint: string
  lastExportTimestampMs: number | null
  lastExportOsuPath: string
  exportForceNewCombo: boolean
  onUpdateSettings: (patch: Partial<Settings>) => void
  timestampRequest: TimestampRequest | null
  onRequestConfirm: (state: ConfirmState) => void
}

const InspectorPanel = forwardRef<InspectorHandle, InspectorPanelProps>(function InspectorPanel(props, ref) {
  const {
    pattern,
    workingRaw,
    folders,
    canvasRef,
    songsDir,
    onSongsDirPersist,
    onPatternSaved,
    onApplyMeta,
    onCreatePattern,
    onDeletePattern,
    onNotify,
    onOpenLightbox,
    onDirtyChange,
    autoWatch,
    onAutoWatchChange,
    clipboardHint,
    lastExportTimestampMs,
    lastExportOsuPath,
    exportForceNewCombo,
    onUpdateSettings,
    timestampRequest,
    onRequestConfirm,
  } = props
  const { t } = useI18n()

  const [tab, setTab] = useState<TabId>('details')
  const [draft, setDraft] = useState<DetailDraft | null>(() => (pattern ? draftFromPattern(pattern) : null))
  const [stats, setStats] = useState<PatternStats | null>(null)
  const [imageUrl, setImageUrl] = useState('')
  const [saving, setSaving] = useState(false)
  const patternRef = useRef<Pattern | null>(pattern)
  patternRef.current = pattern
  const draftRef = useRef<DetailDraft | null>(draft)
  draftRef.current = draft
  const workingRawRef = useRef(workingRaw)
  workingRawRef.current = workingRaw
  const statsRef = useRef<PatternStats | null>(stats)
  statsRef.current = stats

  const notifyError = (err: unknown) => {
    onNotify(t('toast.error_log', { msg: err instanceof Error ? err.message : String(err) }), 'error')
  }

  // Sync the draft from the store whenever the selected pattern (or its saved revision) changes.
  const patternId = pattern?.id ?? null
  const patternUpdatedAt = pattern?.updated_at ?? ''
  useEffect(() => {
    const current = patternRef.current
    setDraft(current ? draftFromPattern(current) : null)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [patternId, patternUpdatedAt])

  useEffect(() => {
    if (!patternId) setStats(null)
  }, [patternId])

  const dirty = useMemo(() => {
    if (!pattern || !draft) return false
    return draftKey(draft) !== draftKey(draftFromPattern(pattern))
  }, [pattern, draft])

  useEffect(() => {
    onDirtyChange(dirty)
  }, [dirty, onDirtyChange])

  // Debounced analysis stats
  const draftBpmRaw = draft?.bpm ?? ''
  const bpmValue = (() => {
    if (draftBpmRaw.trim() === '') return null
    const n = Number(draftBpmRaw)
    return Number.isFinite(n) && n > 0 ? n : null
  })()

  useEffect(() => {
    let cancelled = false
    if (!patternId) {
      setStats(null)
      return
    }
    const handle = window.setTimeout(() => {
      callApi<PatternStats>('analyze_pattern', { hit_objects: workingRaw, bpm: bpmValue })
        .then((res) => {
          if (!cancelled) setStats(res)
        })
        .catch(() => {
          if (!cancelled) setStats(null)
        })
    }, 220)
    return () => {
      cancelled = true
      window.clearTimeout(handle)
    }
  }, [patternId, workingRaw, bpmValue])

  // Load screenshot data URL for the current draft filename
  const screenshotFilename = draft?.screenshot_filename ?? ''
  useEffect(() => {
    let cancelled = false
    if (!screenshotFilename) {
      setImageUrl('')
      return
    }
    callApi<string>('open_image_data_url', { filename: screenshotFilename })
      .then((url) => {
        if (!cancelled) setImageUrl(url || '')
      })
      .catch(() => {
        if (!cancelled) setImageUrl('')
      })
    return () => {
      cancelled = true
    }
  }, [screenshotFilename])

  const patchDraft = (patch: Partial<DetailDraft>) => {
    setDraft((prev) => (prev ? { ...prev, ...patch } : prev))
  }

  const doSave = async (): Promise<boolean> => {
    const current = patternRef.current
    const d = draftRef.current
    if (!current || !d) return false
    const title = d.title.trim()
    if (!title) {
      onNotify(t('toast.error', { msg: t('details.title') }), 'error')
      return false
    }
    let bpm: number | null = null
    if (d.bpm.trim() !== '') {
      const n = Number(d.bpm)
      if (!Number.isFinite(n) || n <= 0) {
        onNotify(t('toast.error', { msg: t('details.bpm') }), 'error')
        return false
      }
      bpm = Math.round(n * 100) / 100
    }
    const csNum = Number(d.cs)
    const cs = Number.isFinite(csNum) ? clamp(csNum, 0, 10) : 4
    const tags = d.tags
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    const now = new Date()
    const updatedAt = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(
      now.getDate(),
    ).padStart(2, '0')} ${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`
    const liveStats = statsRef.current
    const updated: Pattern = {
      ...current,
      title,
      folder: d.folder,
      bpm,
      cs,
      source_map: d.source_map.trim(),
      notes: d.notes,
      tags,
      screenshot_filename: d.screenshot_filename || null,
      before_hit_objects: d.before_hit_objects,
      hit_objects: workingRawRef.current,
      updated_at: updatedAt,
      fingerprint:
        liveStats && liveStats.fingerprint && liveStats.count > 0
          ? liveStats.fingerprint
          : current.fingerprint,
    }
    setSaving(true)
    try {
      const ok = await onPatternSaved(updated)
      if (ok) onNotify(t('toast.saved', { title }), 'ok')
      return ok
    } catch (err) {
      notifyError(err)
      return false
    } finally {
      setSaving(false)
    }
  }

  useImperativeHandle(ref, () => ({
    save: doSave,
    isDirty: () => {
      const current = patternRef.current
      const d = draftRef.current
      if (!current || !d) return false
      return draftKey(d) !== draftKey(draftFromPattern(current))
    },
  }))

  const handleDeletePattern = () => {
    if (!pattern) return
    onDeletePattern(pattern.id)
  }

  // Extracted .osu / clipboard metadata also updates the unsaved Details draft
  // and notifies App so the canvas preview uses the new BPM / CS immediately.
  const handleApplyMeta = (meta: ExtractedMeta) => {
    setDraft((prev) => {
      if (!prev) return prev
      return {
        ...prev,
        bpm: meta.bpm != null && Number.isFinite(Number(meta.bpm)) ? String(meta.bpm) : prev.bpm,
        cs: meta.cs != null && Number.isFinite(Number(meta.cs)) ? String(meta.cs) : prev.cs,
        source_map: meta.source_map ? String(meta.source_map) : prev.source_map,
      }
    })
    onApplyMeta(meta)
  }

  const handlePickImage = async () => {
    try {
      const res = await callApi<{ filename: string; data_url: string } | null>('pick_image')
      if (res && res.filename) {
        patchDraft({ screenshot_filename: res.filename })
        setImageUrl(res.data_url || '')
        onNotify(t('toast.img_attached'), 'ok')
      }
    } catch (err) {
      notifyError(err)
    }
  }

  const handlePasteImage = async () => {
    try {
      const res = await callApi<{ filename: string; data_url: string } | null>('paste_image')
      if (res && res.filename) {
        patchDraft({ screenshot_filename: res.filename })
        setImageUrl(res.data_url || '')
        onNotify(t('toast.img_attached'), 'ok')
      } else {
        onNotify(t('toast.img_clip_empty'), 'warn')
      }
    } catch (err) {
      notifyError(err)
    }
  }

  const handleRemoveImage = () => {
    patchDraft({ screenshot_filename: '' })
    setImageUrl('')
    onNotify(t('toast.img_removed'), 'info')
  }

  const addSuggestedTag = (tag: string) => {
    setDraft((prev) => {
      if (!prev) return prev
      const existing = prev.tags
        .split(',')
        .map((s) => s.trim().toLowerCase())
        .filter(Boolean)
      if (existing.includes(tag.toLowerCase())) return prev
      const next = prev.tags.trim() ? `${prev.tags.trim()}, ${tag}` : tag
      return { ...prev, tags: next }
    })
  }

  const folderOptions = useMemo(() => {
    const set = new Set(folders)
    if (draft?.folder) set.add(draft.folder)
    return Array.from(set)
  }, [folders, draft?.folder])

  useEffect(() => {
    if (timestampRequest) setTab('export_inject')
  }, [timestampRequest])

  const tabs: { id: TabId; label: string }[] = [
    { id: 'details', label: t('tab.details') },
    { id: 'transform', label: t('tab.transform') },
    { id: 'inject', label: t('tab.inject') },
    { id: 'export_inject', label: t('tab.export_inject') },
    { id: 'raw', label: t('tab.raw') },
  ]

  const fmtNum = (value: number | undefined | null, digits = 1): string => {
    if (value == null || !Number.isFinite(Number(value))) return '—'
    return String(Math.round(Number(value) * 10 ** digits) / 10 ** digits)
  }

  const noPatternHint = (
    <div className="flex h-full items-center justify-center p-6 text-center text-xs text-text-dim">
      {t('toast.no_pattern')}
    </div>
  )

  return (
    <aside className="flex h-full min-h-0 w-[clamp(260px,27vw,370px)] min-w-[260px] shrink-0 flex-col border-l border-border bg-surface">
      <div className="flex shrink-0 overflow-x-auto border-b border-border" role="tablist">
        {tabs.map((tb) => (
          <button
            key={tb.id}
            type="button"
            role="tab"
            aria-selected={tab === tb.id}
            className={`tab-btn ${tab === tb.id ? 'tab-btn-active' : ''}`}
            onClick={() => setTab(tb.id)}
          >
            {tb.label}
          </button>
        ))}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {/* Details */}
        <div className={tab === 'details' ? 'p-3' : 'hidden'}>
          {pattern && draft ? (
            <div className="space-y-3">
              <label className="block">
                <span className="label">{t('details.title')}</span>
                <input
                  type="text"
                  className="input"
                  value={draft.title}
                  onChange={(e) => patchDraft({ title: e.target.value })}
                />
              </label>

              <div className="field-row">
                <label className="block">
                  <span className="label">{t('details.folder')}</span>
                  <select
                    className="select"
                    value={draft.folder}
                    onChange={(e) => patchDraft({ folder: e.target.value })}
                  >
                    <option value="">{t('sidebar.uncategorized')}</option>
                    {folderOptions.map((f) => (
                      <option key={f} value={f}>
                        {f}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="grid grid-cols-2 gap-2">
                  <label className="block">
                    <span className="label">{t('details.bpm')}</span>
                    <input
                      type="number"
                      className="input font-mono"
                      value={draft.bpm}
                      onChange={(e) => patchDraft({ bpm: e.target.value })}
                    />
                  </label>
                  <label className="block">
                    <span className="label">{t('details.cs')}</span>
                    <input
                      type="number"
                      step="0.1"
                      min="0"
                      max="10"
                      className="input font-mono"
                      value={draft.cs}
                      onChange={(e) => patchDraft({ cs: e.target.value })}
                    />
                  </label>
                </div>
              </div>

              <label className="block">
                <span className="label">{t('details.source_map')}</span>
                <input
                  type="text"
                  className="input"
                  value={draft.source_map}
                  onChange={(e) => patchDraft({ source_map: e.target.value })}
                />
              </label>

              <label className="block">
                <span className="label">{t('details.tags')}</span>
                <input
                  type="text"
                  className="input"
                  value={draft.tags}
                  onChange={(e) => patchDraft({ tags: e.target.value })}
                />
              </label>

              {stats && stats.suggested_tags && stats.suggested_tags.length > 0 ? (
                <div className="flex flex-wrap items-center gap-1">
                  <span className="text-[10px] text-text-dim">{t('details.suggest_tags')}:</span>
                  {stats.suggested_tags.map((tg) => (
                    <button
                      key={tg}
                      type="button"
                      className="chip hover:border-accent hover:text-accent"
                      onClick={() => addSuggestedTag(tg)}
                      title={tg}
                    >
                      + {tg}
                    </button>
                  ))}
                </div>
              ) : null}

              <label className="block">
                <span className="label">{t('details.notes')}</span>
                <textarea
                  className="input min-h-[64px] resize-y"
                  rows={3}
                  value={draft.notes}
                  onChange={(e) => patchDraft({ notes: e.target.value })}
                />
              </label>

              {/* Analysis stats */}
              <section
                className="border border-border bg-surface-alt p-2"
                style={{ borderRadius: 'var(--radius-sm)' }}
              >
                <h4 className="section-title !mb-1.5">{t('details.stats_title')}</h4>
                <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[11px]">
                  <dt className="text-text-dim">{t('details.stat_objects')}</dt>
                  <dd className="text-right font-mono text-text">{stats ? stats.count : '—'}</dd>
                  <dt className="text-text-dim">{t('details.stat_breakdown')}</dt>
                  <dd className="text-right font-mono text-text">
                    {stats ? `${stats.circles} / ${stats.sliders} / ${stats.spinners}` : '—'}
                  </dd>
                  <dt className="text-text-dim">{t('details.stat_duration')}</dt>
                  <dd className="text-right font-mono text-text">
                    {stats ? `${(stats.duration_ms / 1000).toFixed(2)} s` : '—'}
                  </dd>
                  <dt className="text-text-dim">{t('details.stat_density')}</dt>
                  <dd className="text-right font-mono text-text">
                    {stats ? `${fmtNum(stats.density, 2)} /s` : '—'}
                  </dd>
                  <dt className="text-text-dim">{t('details.stat_spacing')}</dt>
                  <dd className="text-right font-mono text-text">
                    {stats
                      ? `${fmtNum(stats.avg_spacing)} / ${fmtNum(stats.min_spacing)} / ${fmtNum(stats.max_spacing)}`
                      : '—'}
                  </dd>
                  <dt className="text-text-dim">{t('details.stat_angle')}</dt>
                  <dd className="text-right font-mono text-text">
                    {stats ? `${fmtNum(stats.avg_angle)}°` : '—'}
                  </dd>
                  <dt className="text-text-dim">{t('details.stat_rhythm')}</dt>
                  <dd className="text-right font-mono text-text">
                    {stats ? `${stats.rhythm} · ${stats.archetype}` : '—'}
                  </dd>
                  <dt className="text-text-dim">{t('details.stat_fingerprint')}</dt>
                  <dd
                    className="truncate text-right font-mono text-text"
                    title={stats?.fingerprint || ''}
                  >
                    {stats?.fingerprint ? stats.fingerprint.slice(0, 12) : '—'}
                  </dd>
                </dl>
                {stats && stats.errors && stats.errors.length > 0 ? (
                  <div className="mt-1.5 text-[10px] text-danger">
                    {t('raw.valid_err', { errors: stats.errors.length })}
                  </div>
                ) : null}
              </section>

              {/* Screenshot */}
              <section
                className="border border-border bg-surface-alt p-2"
                style={{ borderRadius: 'var(--radius-sm)' }}
              >
                <h4 className="section-title !mb-1.5">{t('details.screenshot_title')}</h4>
                {draft.screenshot_filename && imageUrl ? (
                  <button
                    type="button"
                    className="mb-2 block w-full overflow-hidden border border-border"
                    style={{ borderRadius: 'var(--radius-sm)' }}
                    onClick={() => onOpenLightbox(imageUrl)}
                    title={t('details.screenshot_view')}
                  >
                    <img
                      src={imageUrl}
                      alt="screenshot"
                      className="max-h-40 w-full object-contain"
                      draggable={false}
                    />
                  </button>
                ) : (
                  <div className="mb-2 text-[11px] text-text-dim">{t('details.screenshot_none')}</div>
                )}
                <div className="grid grid-cols-2 gap-1.5">
                  <button type="button" className="btn" onClick={handlePickImage}>
                    {t('details.screenshot_pick')}
                  </button>
                  <button type="button" className="btn" onClick={handlePasteImage}>
                    {t('details.screenshot_paste')}
                  </button>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => imageUrl && onOpenLightbox(imageUrl)}
                    disabled={!imageUrl}
                  >
                    {t('details.screenshot_view')}
                  </button>
                  <button
                    type="button"
                    className="btn"
                    onClick={handleRemoveImage}
                    disabled={!draft.screenshot_filename}
                  >
                    {t('details.screenshot_remove')}
                  </button>
                </div>
              </section>

              {/* Before (ghost) raw — lightweight collapsible */}
              <details className="border border-border bg-surface-alt p-2" style={{ borderRadius: 'var(--radius-sm)' }}>
                <summary className="cursor-pointer text-[11px] font-semibold text-text-muted">
                  Before / Ghost (before_hit_objects)
                </summary>
                <textarea
                  className="input mt-2 min-h-[70px] resize-y font-mono text-[10px]"
                  spellCheck={false}
                  value={draft.before_hit_objects}
                  onChange={(e) => patchDraft({ before_hit_objects: e.target.value })}
                  placeholder="x,y,time,type,hitSound,objectParams"
                />
              </details>

              <div className="flex gap-2">
                <button
                  type="button"
                  className="btn btn-primary flex-1"
                  onClick={() => void doSave()}
                  disabled={saving}
                >
                  {t('details.save_btn')}
                </button>
                <button
                  type="button"
                  className="btn btn-danger"
                  onClick={handleDeletePattern}
                  disabled={saving}
                >
                  {t('details.delete_btn')}
                </button>
              </div>
            </div>
          ) : (
            noPatternHint
          )}
        </div>

        {/* Transform */}
        <div className={tab === 'transform' ? 'p-3' : 'hidden'}>
          {pattern ? (
            <TransformTab
              patternId={patternId}
              workingRaw={workingRaw}
              canvasRef={canvasRef}
              onNotify={onNotify}
            />
          ) : (
            noPatternHint
          )}
        </div>

        {/* Inject */}
        <div className={tab === 'inject' ? 'p-3' : 'hidden'}>
          <InjectTab
            pattern={pattern}
            patternId={patternId}
            workingRaw={workingRaw}
            canvasRef={canvasRef}
            songsDirInitial={songsDir}
            onSongsDirPersist={onSongsDirPersist}
            onApplyMeta={handleApplyMeta}
            onCreatePattern={onCreatePattern}
            onNotify={onNotify}
            autoWatch={autoWatch}
            onAutoWatchChange={onAutoWatchChange}
            clipboardHint={clipboardHint}
          />
        </div>

        {/* Export / Inject at timestamp */}
        <div className={tab === 'export_inject' ? 'p-3' : 'hidden'}>
          <ExportInjectTab
            pattern={pattern}
            workingRaw={workingRaw}
            songsDirInitial={songsDir}
            lastExportTimestampMs={lastExportTimestampMs}
            lastExportOsuPath={lastExportOsuPath}
            forceNewCombo={exportForceNewCombo}
            onUpdateSettings={onUpdateSettings}
            onSongsDirPersist={onSongsDirPersist}
            timestampRequest={timestampRequest}
            onNotify={onNotify}
            onRequestConfirm={onRequestConfirm}
          />
        </div>

        {/* Raw */}
        <div className={tab === 'raw' ? 'flex h-full min-h-0 flex-col p-3' : 'hidden'}>
          {pattern ? (
            <RawTab
              patternId={patternId}
              workingRaw={workingRaw}
              canvasRef={canvasRef}
              onNotify={onNotify}
            />
          ) : (
            noPatternHint
          )}
        </div>
      </div>
    </aside>
  )
})

export default InspectorPanel

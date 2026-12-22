import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import type { BeatmapEntry, Pattern, Preset } from '../types'
import { callApi } from '../lib/api'
import { useI18n } from '../lib/i18n'
import { parseHitObjects } from '../lib/osu'
import { readCanvasColors, renderStaticToCanvas } from '../lib/canvasDraw'

/* ========================================================================== */
/* Shared modal shell                                                         */
/* ========================================================================== */

interface ModalProps {
  title: string
  onClose: () => void
  children: ReactNode
  footer?: ReactNode
  widthClass?: string
  maxHeightClass?: string
  label?: string
}

function Modal({ title, onClose, children, footer, widthClass = 'w-[460px]', maxHeightClass = 'max-h-[88vh]', label }: ModalProps) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={label || title}
        className={`panel flex ${maxHeightClass} ${widthClass} max-w-[94vw] flex-col shadow-2xl`}
      >
        <div className="flex shrink-0 items-center justify-between gap-2 border-b border-border px-4 py-2.5">
          <h2 className="min-w-0 truncate text-sm font-semibold text-text">{title}</h2>
          <button type="button" className="btn btn-ghost shrink-0 px-2 py-0.5" onClick={onClose} aria-label="close">
            ✕
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-4">{children}</div>
        {footer ? (
          <div className="flex shrink-0 flex-wrap items-center justify-end gap-2 border-t border-border px-4 py-2.5">{footer}</div>
        ) : null}
      </div>
    </div>
  )
}

/* ========================================================================== */
/* Prompt & Confirm (replaces window.prompt / window.confirm inside WebView2) */
/* ========================================================================== */

export interface PromptState {
  title: string
  label: string
  initial: string
  confirmLabel: string
  onSubmit: (value: string) => void
}

export function PromptDialog({ state, onClose }: { state: PromptState | null; onClose: () => void }) {
  const { t } = useI18n()
  const [value, setValue] = useState('')
  const inputRef = useRef<HTMLInputElement | null>(null)

  useEffect(() => {
    if (state) {
      setValue(state.initial)
      window.setTimeout(() => inputRef.current?.select(), 20)
    }
  }, [state])

  if (!state) return null
  const submit = () => {
    const trimmed = value.trim()
    if (!trimmed) return
    state.onSubmit(trimmed)
    onClose()
  }
  return (
    <Modal
      title={state.title}
      onClose={onClose}
      widthClass="w-[400px]"
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t('dialog.cancel')}
          </button>
          <button type="button" className="btn btn-primary" onClick={submit} disabled={!value.trim()}>
            {state.confirmLabel || t('dialog.ok')}
          </button>
        </>
      }
    >
      <label className="block">
        <span className="label">{state.label}</span>
        <input
          ref={inputRef}
          type="text"
          className="input"
          value={value}
          autoFocus
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              submit()
            }
          }}
        />
      </label>
    </Modal>
  )
}

export interface ConfirmState {
  title: string
  message: string
  confirmLabel?: string
  danger?: boolean
  onConfirm: () => void
}

export function ConfirmDialog({ state, onClose }: { state: ConfirmState | null; onClose: () => void }) {
  const { t } = useI18n()
  if (!state) return null
  return (
    <Modal
      title={state.title}
      onClose={onClose}
      widthClass="w-[420px]"
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t('dialog.cancel')}
          </button>
          <button
            type="button"
            className={`btn ${state.danger === false ? 'btn-primary' : 'btn-danger'}`}
            onClick={() => {
              state.onConfirm()
              onClose()
            }}
          >
            {state.confirmLabel || t('dialog.ok')}
          </button>
        </>
      }
    >
      <p className="whitespace-pre-line text-xs leading-relaxed text-text-muted">{state.message}</p>
    </Modal>
  )
}

/* ========================================================================== */
/* New pattern                                                                */
/* ========================================================================== */

export interface NewPatternDraft {
  title: string
  folder: string
  bpm: number | null
  cs: number
  tags: string[]
  hit_objects: string
}

const DEFAULT_NEW_HIT_OBJECTS = '192,192,1000,5,0,0:0:0:0:\n320,192,1167,1,0,0:0:0:0:'

interface NewPatternDialogProps {
  open: boolean
  folders: string[]
  defaultFolder: string
  defaultCs: number
  busy: boolean
  onClose: () => void
  onCreate: (draft: NewPatternDraft) => void
}

export function NewPatternDialog({ open, folders, defaultFolder, defaultCs, busy, onClose, onCreate }: NewPatternDialogProps) {
  const { t } = useI18n()
  const [title, setTitle] = useState('New Pattern')
  const [folder, setFolder] = useState('')
  const [bpm, setBpm] = useState('180')
  const [cs, setCs] = useState(String(defaultCs ?? 4))
  const [tags, setTags] = useState('')
  const [hitObjects, setHitObjects] = useState(DEFAULT_NEW_HIT_OBJECTS)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!open) return
    setTitle('New Pattern')
    setFolder(defaultFolder && folders.includes(defaultFolder) ? defaultFolder : '')
    setBpm('180')
    setCs(String(defaultCs ?? 4))
    setTags('')
    setHitObjects(DEFAULT_NEW_HIT_OBJECTS)
    setError('')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  if (!open) return null

  const submit = () => {
    const cleanTitle = title.trim()
    if (!cleanTitle) {
      setError(t('toast.error', { msg: t('details.title') }))
      return
    }
    let bpmNum: number | null = null
    if (bpm.trim() !== '') {
      const n = Number(bpm)
      if (!Number.isFinite(n) || n <= 0) {
        setError(t('toast.error', { msg: t('details.bpm') }))
        return
      }
      bpmNum = Math.round(n * 100) / 100
    }
    const csRaw = Number(cs)
    const csNum = Number.isFinite(csRaw) ? Math.max(0, Math.min(10, csRaw)) : 4
    onCreate({
      title: cleanTitle,
      folder,
      bpm: bpmNum,
      cs: csNum,
      tags: tags
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean),
      hit_objects: hitObjects.trim(),
    })
  }

  return (
    <Modal
      title={t('dialog.new_title')}
      onClose={onClose}
      widthClass="w-[500px]"
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t('dialog.cancel')}
          </button>
          <button type="button" className="btn btn-primary" onClick={submit} disabled={busy}>
            {t('dialog.new_create')}
          </button>
        </>
      }
    >
      <div className="space-y-3">
        <label className="block">
          <span className="label">{t('details.title')}</span>
          <input type="text" className="input" value={title} autoFocus onChange={(e) => setTitle(e.target.value)} />
        </label>
        <div className="field-row">
          <label className="block">
            <span className="label">{t('details.folder')}</span>
            <select className="select" value={folder} onChange={(e) => setFolder(e.target.value)}>
              <option value="">{t('sidebar.uncategorized')}</option>
              {folders.map((f) => (
                <option key={f} value={f}>
                  {f}
                </option>
              ))}
            </select>
          </label>
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="label">{t('details.bpm')}</span>
              <input type="number" className="input font-mono" value={bpm} onChange={(e) => setBpm(e.target.value)} />
            </label>
            <label className="block">
              <span className="label">{t('details.cs')}</span>
              <input
                type="number"
                step="0.1"
                min="0"
                max="10"
                className="input font-mono"
                value={cs}
                onChange={(e) => setCs(e.target.value)}
              />
            </label>
          </div>
        </div>
        <label className="block">
          <span className="label">{t('details.tags')}</span>
          <input type="text" className="input" value={tags} onChange={(e) => setTags(e.target.value)} />
        </label>
        <label className="block">
          <span className="label">[HitObjects]</span>
          <textarea
            className="input min-h-[130px] resize-y whitespace-pre font-mono text-[11px] leading-relaxed"
            spellCheck={false}
            value={hitObjects}
            onChange={(e) => setHitObjects(e.target.value)}
          />
        </label>
        {error ? <div className="text-[11px] text-danger">{error}</div> : null}
      </div>
    </Modal>
  )
}

/* ========================================================================== */
/* 14 Built-in presets                                                        */
/* ========================================================================== */

const PREVIEW_W = 440
const PREVIEW_H = 330

function PresetPreview({ preset, showGhost, themeKey }: { preset: Preset; showGhost: boolean; themeKey: string }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    try {
      const parsed = parseHitObjects(preset.hit_objects || '')
      renderStaticToCanvas(canvas, {
        width: PREVIEW_W,
        height: PREVIEW_H,
        dpr: 1,
        view: { zoom: 1, panX: 0, panY: 0 },
        cs: 4,
        bpm: preset.bpm ?? null,
        showGrid: false,
        showFlow: false,
        showNumbers: true,
        showSpacing: false,
        showGhost,
        ghostRaw: preset.before_hit_objects || '',
        objects: parsed.objects,
        colors: readCanvasColors(),
        previewActive: false,
        lite: false,
      })
    } catch {
      // ignore malformed preview
    }
  }, [preset, showGhost, themeKey])

  return (
    <canvas
      ref={canvasRef}
      className="h-auto w-full"
      style={{ aspectRatio: `${PREVIEW_W} / ${PREVIEW_H}`, borderRadius: 'var(--radius-sm)' }}
      aria-label={preset.title}
    />
  )
}

interface PresetsDialogProps {
  open: boolean
  presets: Preset[]
  themeKey: string
  busy: boolean
  onClose: () => void
  onLoad: (ids: string[] | null) => void
}

export function PresetsDialog({ open, presets, themeKey, busy, onClose, onLoad }: PresetsDialogProps) {
  const { t } = useI18n()
  const [checked, setChecked] = useState<Record<string, boolean>>({})
  const [activeId, setActiveId] = useState<string>('')
  const [showGhost, setShowGhost] = useState(true)

  useEffect(() => {
    if (!open) return
    const next: Record<string, boolean> = {}
    for (const p of presets) next[p.id] = true
    setChecked(next)
    setActiveId(presets[0]?.id || '')
    setShowGhost(true)
  }, [open, presets])

  const active = useMemo(
    () => presets.find((p) => p.id === activeId) || presets[0] || null,
    [presets, activeId],
  )

  if (!open) return null

  const selectedIds = presets.filter((p) => checked[p.id]).map((p) => p.id)

  return (
    <Modal
      title={t('dialog.presets_title')}
      onClose={onClose}
      widthClass="w-[880px]"
      maxHeightClass="max-h-[92vh]"
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t('dialog.close')}
          </button>
          <button
            type="button"
            className="btn btn-soft"
            disabled={busy || selectedIds.length === 0}
            onClick={() => onLoad(selectedIds)}
          >
            {t('dialog.presets_load_selected')}
          </button>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => onLoad(null)}>
            {t('dialog.presets_load_all')}
          </button>
        </>
      }
    >
      <p className="mb-3 text-xs leading-relaxed text-text-muted">{t('dialog.presets_desc')}</p>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        {/* Checklist */}
        <div className="flex min-h-0 flex-col border border-border bg-surface-alt p-2" style={{ borderRadius: 'var(--radius-sm)' }}>
          <div className="mb-2 flex items-center gap-1.5">
            <button
              type="button"
              className="btn btn-primary px-2 py-1 text-[11px]"
              onClick={() => {
                const next: Record<string, boolean> = {}
                for (const p of presets) next[p.id] = true
                setChecked(next)
              }}
            >
              {t('dialog.presets_select_all')}
            </button>
            <button
              type="button"
              className="btn px-2 py-1 text-[11px]"
              onClick={() => setChecked({})}
            >
              {t('dialog.presets_select_none')}
            </button>
            <span className="ml-auto font-mono text-[10px] text-text-dim">
              {selectedIds.length}/{presets.length}
            </span>
          </div>
          <div className="max-h-[340px] space-y-1 overflow-y-auto pr-1">
            {presets.map((p) => (
              <div
                key={p.id}
                className={`flex items-center gap-2 border px-1.5 py-1 ${
                  active?.id === p.id ? 'border-accent bg-accent-soft' : 'border-transparent'
                }`}
                style={{ borderRadius: 'var(--radius-sm)' }}
              >
                <input
                  type="checkbox"
                  className="themed-check shrink-0"
                  checked={Boolean(checked[p.id])}
                  onChange={(e) => setChecked((prev) => ({ ...prev, [p.id]: e.target.checked }))}
                  aria-label={p.title}
                />
                <button
                  type="button"
                  className="min-w-0 flex-1 truncate text-left text-[11px] text-text hover:text-accent"
                  onClick={() => setActiveId(p.id)}
                  title={`[${p.category}] ${p.title}`}
                >
                  <span className="text-text-dim">[{p.category}]</span> {p.title}
                </button>
              </div>
            ))}
          </div>
        </div>

        {/* Preview */}
        <div className="flex min-h-0 flex-col border border-border bg-surface-alt p-2.5" style={{ borderRadius: 'var(--radius-sm)' }}>
          {active ? (
            <>
              <div className="mb-1 truncate text-xs font-semibold text-text" title={active.title}>
                [{active.category}] {active.title}
                <span className="ml-1 font-mono text-[10px] font-normal text-text-muted">{active.bpm ?? '—'} BPM</span>
              </div>
              <div className="overflow-hidden border border-border" style={{ borderRadius: 'var(--radius-sm)' }}>
                <PresetPreview preset={active} showGhost={showGhost} themeKey={themeKey} />
              </div>
              <label className="mt-2 flex cursor-pointer items-center gap-2 text-[11px] text-text-muted">
                <input
                  type="checkbox"
                  className="themed-check"
                  checked={showGhost}
                  onChange={(e) => setShowGhost(e.target.checked)}
                />
                {t('dialog.presets_before')}
              </label>
              {active.tags && active.tags.length > 0 ? (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {active.tags.map((tg) => (
                    <span key={tg} className="chip">
                      {tg}
                    </span>
                  ))}
                </div>
              ) : null}
              <p className="mt-1.5 whitespace-pre-line text-[11px] leading-relaxed text-text-muted">
                {active.notes || ''}
              </p>
            </>
          ) : (
            <div className="flex h-full items-center justify-center text-xs text-text-dim">—</div>
          )}
        </div>
      </div>
    </Modal>
  )
}

/* ========================================================================== */
/* Export                                                                     */
/* ========================================================================== */

export type ExportFormat = 'html' | 'json' | 'osupack' | 'txt'
export type ExportScope = 'current' | 'filtered' | 'all'

export interface ExportRequest {
  scope: ExportScope
  format: ExportFormat
  title: string
}

const FORMAT_EXT: Record<ExportFormat, string> = {
  html: '.html',
  json: '.json',
  osupack: '.osupack',
  txt: '.txt',
}

interface ExportDialogProps {
  open: boolean
  hasCurrent: boolean
  filteredCount: number
  allCount: number
  busy: boolean
  onClose: () => void
  onExport: (req: ExportRequest) => Promise<boolean>
}

export function ExportDialog({ open, hasCurrent, filteredCount, allCount, busy, onClose, onExport }: ExportDialogProps) {
  const { t } = useI18n()
  const [scope, setScope] = useState<ExportScope>('filtered')
  const [format, setFormat] = useState<ExportFormat>('html')
  const [title, setTitle] = useState('osu! Pattern Library Export')
  const [working, setWorking] = useState(false)

  useEffect(() => {
    if (!open) return
    setScope(filteredCount > 0 || !hasCurrent ? 'filtered' : 'current')
    setFormat('html')
    setTitle('osu! Pattern Library Export')
  }, [open, hasCurrent, filteredCount])

  if (!open) return null

  const submit = async () => {
    setWorking(true)
    try {
      const ok = await onExport({ scope, format, title: title.trim() || 'osu! Pattern Library Export' })
      if (ok) onClose()
    } finally {
      setWorking(false)
    }
  }

  const disabled = busy || working

  return (
    <Modal
      title={t('dialog.export_title')}
      onClose={onClose}
      widthClass="w-[480px]"
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t('dialog.cancel')}
          </button>
          <button type="button" className="btn btn-primary" onClick={() => void submit()} disabled={disabled}>
            {working ? '…' : t('dialog.export_btn')}
          </button>
        </>
      }
    >
      <div className="space-y-4">
        <fieldset>
          <legend className="label">{t('dialog.export_scope')}</legend>
          <div className="space-y-1.5">
            <label className="flex cursor-pointer items-center gap-2 text-xs text-text">
              <input
                type="radio"
                name="export-scope"
                className="themed-radio"
                checked={scope === 'current'}
                disabled={!hasCurrent}
                onChange={() => setScope('current')}
              />
              {t('dialog.export_current')}
            </label>
            <label className="flex cursor-pointer items-center gap-2 text-xs text-text">
              <input
                type="radio"
                name="export-scope"
                className="themed-radio"
                checked={scope === 'filtered'}
                onChange={() => setScope('filtered')}
              />
              {t('dialog.export_filtered', { count: filteredCount })}
            </label>
            <label className="flex cursor-pointer items-center gap-2 text-xs text-text">
              <input
                type="radio"
                name="export-scope"
                className="themed-radio"
                checked={scope === 'all'}
                onChange={() => setScope('all')}
              />
              {t('dialog.export_all', { count: allCount })}
            </label>
          </div>
        </fieldset>

        <fieldset>
          <legend className="label">{t('dialog.export_format')}</legend>
          <div className="space-y-1.5">
            {(
              [
                ['html', t('dialog.export_html')],
                ['json', t('dialog.export_json')],
                ['osupack', t('dialog.export_pack')],
                ['txt', t('dialog.export_txt')],
              ] as [ExportFormat, string][]
            ).map(([fmt, label]) => (
              <label key={fmt} className="flex cursor-pointer items-center gap-2 text-xs text-text">
                <input
                  type="radio"
                  name="export-format"
                  className="themed-radio"
                  checked={format === fmt}
                  onChange={() => setFormat(fmt)}
                />
                {label}
                <span className="ml-auto font-mono text-[10px] text-text-dim">{FORMAT_EXT[fmt]}</span>
              </label>
            ))}
          </div>
        </fieldset>

        <label className="block">
          <span className="label">{t('dialog.export_name')}</span>
          <input type="text" className="input" value={title} onChange={(e) => setTitle(e.target.value)} />
        </label>
      </div>
    </Modal>
  )
}

/* ========================================================================== */
/* Import                                                                     */
/* ========================================================================== */

interface ImportResult {
  patterns: Pattern[]
  added: number
  skipped: number
}

interface ExtractClipboardResult {
  hit_objects: string
  count: number
  bpm: number | null
  cs: number
  source_map: string
  start_ms: number
}

interface ImportDialogProps {
  open: boolean
  onClose: () => void
  onPatternsImported: (patterns: Pattern[], selectId?: string) => void
  onNotify: (message: string, level?: 'info' | 'ok' | 'warn' | 'error') => void
}

export function ImportDialog({ open, onClose, onPatternsImported, onNotify }: ImportDialogProps) {
  const { t } = useI18n()
  const [skipDup, setSkipDup] = useState(true)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (open) {
      setSkipDup(true)
      setBusy(false)
    }
  }, [open])

  if (!open) return null

  const fail = (err: unknown) => {
    onNotify(t('toast.error', { msg: err instanceof Error ? err.message : String(err) }), 'error')
  }

  const importFile = async (kind: 'json' | 'osupack' | 'osu') => {
    setBusy(true)
    try {
      const path = await callApi<string>('pick_open_file', { kind })
      if (!path) return
      const res = await callApi<ImportResult>('import_patterns', {
        kind,
        path,
        skip_duplicates: skipDup,
      })
      onPatternsImported(res.patterns)
      onNotify(t('toast.imported', { count: res.added, skipped: res.skipped }), 'ok')
      onClose()
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }

  const importClipboard = async () => {
    setBusy(true)
    try {
      const res = await callApi<ExtractClipboardResult>('extract_clipboard', { content: '', editor_text: '' })
      if (!res.hit_objects || res.count <= 0) {
        onNotify(t('inject.clip_idle'), 'warn')
        return
      }
      const created = await callApi<{ pattern: Pattern; patterns: Pattern[] }>('create_pattern', {
        title: `[Clipboard] ${res.count} objects`.slice(0, 90),
        hit_objects: res.hit_objects,
        bpm: res.bpm,
        cs: res.cs || 4,
        tags: ['imported', 'clipboard'],
        folder: '',
        source_map: res.source_map || '',
        notes: 'Imported from osu! Editor clipboard',
      })
      onPatternsImported(created.patterns, created.pattern.id)
      onNotify(t('toast.imported', { count: 1, skipped: 0 }), 'ok')
      onClose()
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title={t('dialog.import_title')} onClose={onClose} widthClass="w-[440px]">
      <div className="space-y-3">
        <label className="flex cursor-pointer items-center gap-2 text-xs text-text">
          <input
            type="checkbox"
            className="themed-check"
            checked={skipDup}
            onChange={(e) => setSkipDup(e.target.checked)}
          />
          {t('dialog.import_skip_dup')}
        </label>
        <div className="space-y-2">
          <button type="button" className="btn btn-primary w-full py-2" disabled={busy} onClick={() => void importFile('json')}>
            {t('dialog.import_json')}
          </button>
          <button type="button" className="btn btn-primary w-full py-2" disabled={busy} onClick={() => void importFile('osupack')}>
            {t('dialog.import_pack')}
          </button>
          <button type="button" className="btn w-full py-2" disabled={busy} onClick={() => void importFile('osu')}>
            {t('dialog.import_osu')}
          </button>
          <button type="button" className="btn w-full py-2" disabled={busy} onClick={() => void importClipboard()}>
            {t('dialog.import_clip')}
          </button>
        </div>
        <div className="flex justify-end pt-1">
          <button type="button" className="btn btn-ghost" onClick={onClose}>
            {t('dialog.close')}
          </button>
        </div>
      </div>
    </Modal>
  )
}

/* ========================================================================== */
/* Screenshot lightbox                                                        */
/* ========================================================================== */

interface LightboxProps {
  url: string | null
  title?: string
  onClose: () => void
}

export function Lightbox({ url, title, onClose }: LightboxProps) {
  useEffect(() => {
    if (!url) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [url, onClose])

  if (!url) return null
  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/80 p-6"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
      role="dialog"
      aria-modal="true"
      aria-label={title || 'Screenshot'}
    >
      <div
        className="panel relative flex max-h-full max-w-full flex-col overflow-hidden shadow-2xl"
        style={{ borderRadius: 'var(--radius)' }}
      >
        <div className="flex shrink-0 items-center justify-between gap-4 border-b border-border px-4 py-2">
          <span className="truncate text-xs font-semibold text-text">{title || 'Screenshot'}</span>
          <button type="button" className="btn btn-ghost px-2 py-0.5" onClick={onClose}>
            ✕
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-auto bg-canvas-bg p-2">
          <img src={url} alt={title || 'Screenshot'} className="mx-auto max-h-[78vh] max-w-full object-contain" draggable={false} />
        </div>
      </div>
    </div>
  )
}

/* Re-export for App convenience (BeatmapEntry used by type-only consumers). */
export type { BeatmapEntry }

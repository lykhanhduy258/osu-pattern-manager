import { useEffect, useMemo, useState } from 'react'
import type { BeatmapEntry, LoadedOsuMeta, Pattern, Settings } from '../../types'
import { callApi } from '../../lib/api'
import { useI18n } from '../../lib/i18n'
import { parseHitObjects } from '../../lib/osu'
import type { ConfirmState } from '../Dialogs'

interface TimestampParseResult {
  valid: boolean
  ms: number | null
  formatted: string
}

interface TargetCheckResult {
  path: string
  exists: boolean
  backup_available: boolean
  file_name: string
}

export interface ExportInjectPreview {
  start_ms: number
  end_ms: number
  formatted_start: string
  formatted_end: string
  inject_count: number
  replaced_count: number
  replaced_times?: number[]
  target_path?: string
  file_name?: string
  backup_available?: boolean
}

export interface ExportInjectResult {
  target_path: string
  backup_path: string
  backup_created: boolean
  start_ms: number
  end_ms: number
  formatted_start: string
  formatted_end: string
  injected_count: number
  inject_count: number
  replaced_count: number
  replaced_times?: number[]
  file_name: string
}

export interface TimestampRequest {
  ms: number
  formatted: string
  nonce: number
}

interface ExportInjectTabProps {
  pattern: Pattern | null
  workingRaw: string
  songsDirInitial: string
  lastExportTimestampMs: number | null
  lastExportOsuPath: string
  forceNewCombo: boolean
  onUpdateSettings: (patch: Partial<Settings>) => void
  onSongsDirPersist: (dir: string) => void
  timestampRequest: TimestampRequest | null
  onNotify: (message: string, level?: 'info' | 'ok' | 'warn' | 'error') => void
  onRequestConfirm: (state: ConfirmState) => void
}

function fileBaseName(path: string): string {
  const parts = path.split(/[\\/]/)
  return parts[parts.length - 1] || ''
}

function formatMs(ms: number): string {
  const total = Math.max(0, Math.round(Number(ms) || 0))
  const minutes = Math.floor(total / 60000)
  const seconds = Math.floor((total % 60000) / 1000)
  const millis = total % 1000
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}:${String(millis).padStart(3, '0')}`
}

export function ExportInjectTab(props: ExportInjectTabProps) {
  const {
    pattern,
    workingRaw,
    songsDirInitial,
    lastExportTimestampMs,
    lastExportOsuPath,
    forceNewCombo,
    onUpdateSettings,
    onSongsDirPersist,
    timestampRequest,
    onNotify,
    onRequestConfirm,
  } = props
  const { t } = useI18n()

  const [targetPath, setTargetPath] = useState(() => String(lastExportOsuPath || ''))
  const [targetMissing, setTargetMissing] = useState(false)
  const [backupAvailable, setBackupAvailable] = useState(false)
  const [picking, setPicking] = useState(false)
  const [songsDir, setSongsDir] = useState(songsDirInitial)
  const [scanning, setScanning] = useState(false)
  const [beatmaps, setBeatmaps] = useState<BeatmapEntry[] | null>(null)
  const [songsSearch, setSongsSearch] = useState('')
  const [selectedBeatmap, setSelectedBeatmap] = useState('')
  const [timestampText, setTimestampText] = useState(() =>
    lastExportTimestampMs != null && Number.isFinite(Number(lastExportTimestampMs))
      ? formatMs(Number(lastExportTimestampMs))
      : '',
  )
  const [timestampParsed, setTimestampParsed] = useState<{ ms: number; formatted: string } | null>(null)
  const [timestampInvalid, setTimestampInvalid] = useState(false)
  const [preview, setPreview] = useState<ExportInjectPreview | null>(null)
  const [previewError, setPreviewError] = useState('')
  const [previewLoading, setPreviewLoading] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [undoing, setUndoing] = useState(false)
  const [previewNonce, setPreviewNonce] = useState(0)

  const hasPattern = Boolean(pattern)
  const patternCount = useMemo(() => {
    if (!pattern || !workingRaw.trim()) return 0
    return parseHitObjects(workingRaw).objects.length
  }, [pattern, workingRaw])

  useEffect(() => {
    setSongsDir(songsDirInitial)
  }, [songsDirInitial])

  /* --------------------------- Target .osu checking ------------------------ */
  useEffect(() => {
    let cancelled = false
    if (!targetPath.trim()) {
      setTargetMissing(false)
      setBackupAvailable(false)
      return
    }
    callApi<TargetCheckResult>('check_osu_target', { path: targetPath.trim() })
      .then((res) => {
        if (cancelled) return
        setTargetMissing(!res.exists)
        setBackupAvailable(Boolean(res.backup_available))
      })
      .catch(() => {
        if (!cancelled) {
          setTargetMissing(false)
          setBackupAvailable(false)
        }
      })
    return () => {
      cancelled = true
    }
  }, [targetPath])

  /* ----------------------- Timestamp request from toast -------------------- */
  useEffect(() => {
    if (!timestampRequest) return
    setTimestampText(timestampRequest.formatted)
    setTimestampParsed({ ms: timestampRequest.ms, formatted: timestampRequest.formatted })
    setTimestampInvalid(false)
  }, [timestampRequest])

  /* -------------------- Debounced parse + preview (~150ms) ----------------- */
  useEffect(() => {
    let cancelled = false
    const trimmed = timestampText.trim()
    if (!trimmed) {
      setTimestampParsed(null)
      setTimestampInvalid(false)
      setPreview(null)
      setPreviewError('')
      setPreviewLoading(false)
      return
    }
    const handle = window.setTimeout(() => {
      void (async () => {
        try {
          const parsed = await callApi<TimestampParseResult>('parse_timestamp', { text: trimmed })
          if (cancelled) return
          if (!parsed.valid || parsed.ms == null) {
            setTimestampParsed(null)
            setTimestampInvalid(true)
            setPreview(null)
            setPreviewError('')
            setPreviewLoading(false)
            return
          }
          const normalizedMs = Number(parsed.ms)
          const formatted = parsed.formatted || formatMs(normalizedMs)
          setTimestampParsed({ ms: normalizedMs, formatted })
          setTimestampInvalid(false)
          if (!targetPath.trim() || !hasPattern || !workingRaw.trim()) {
            setPreview(null)
            setPreviewError('')
            setPreviewLoading(false)
            return
          }
          setPreviewLoading(true)
          try {
            const res = await callApi<ExportInjectPreview>('preview_export_inject', {
              path: targetPath.trim(),
              hit_objects: workingRaw,
              target_ms: normalizedMs,
              force_new_combo_first: forceNewCombo,
            })
            if (cancelled) return
            setPreview(res)
            setPreviewError('')
            if (typeof res.backup_available === 'boolean') {
              setBackupAvailable(res.backup_available)
            }
            setTargetMissing(false)
          } catch (err) {
            if (cancelled) return
            setPreview(null)
            setPreviewError(err instanceof Error ? err.message : String(err))
          } finally {
            if (!cancelled) setPreviewLoading(false)
          }
        } catch (err) {
          if (cancelled) return
          setTimestampParsed(null)
          setTimestampInvalid(true)
          setPreview(null)
          setPreviewError('')
          setPreviewLoading(false)
        }
      })()
    }, 150)
    return () => {
      cancelled = true
      window.clearTimeout(handle)
    }
  }, [timestampText, targetPath, workingRaw, forceNewCombo, hasPattern, previewNonce])

  const notifyError = (err: unknown) => {
    onNotify(t('toast.error_log', { msg: err instanceof Error ? err.message : String(err) }), 'error')
  }

  /* ------------------------------ Target pickers --------------------------- */
  const selectTarget = (path: string) => {
    const cleaned = path.trim()
    if (!cleaned) return
    setTargetPath(cleaned)
    onUpdateSettings({ last_export_osu_path: cleaned })
  }

  const handlePickOsu = async () => {
    setPicking(true)
    try {
      const meta = await callApi<LoadedOsuMeta | null>('pick_osu_file')
      if (meta && meta.path) selectTarget(meta.path)
    } catch (err) {
      notifyError(err)
    } finally {
      setPicking(false)
    }
  }

  const handleScanSongs = async () => {
    if (!songsDir.trim()) {
      onNotify(t('toast.songs_not_found'), 'warn')
      return
    }
    setScanning(true)
    setBeatmaps(null)
    setSelectedBeatmap('')
    try {
      const list = await callApi<BeatmapEntry[]>('scan_songs', { songs_dir: songsDir.trim() })
      setBeatmaps(list)
      onSongsDirPersist(songsDir.trim())
    } catch (err) {
      notifyError(err)
    } finally {
      setScanning(false)
    }
  }

  const filteredBeatmaps = useMemo(() => {
    if (!beatmaps) return []
    const q = songsSearch.trim().toLowerCase()
    const list = q
      ? beatmaps.filter((b) => b.search_blob.includes(q) || b.display_name.toLowerCase().includes(q))
      : beatmaps
    return list.slice(0, 150)
  }, [beatmaps, songsSearch])

  const handleUseBeatmap = () => {
    if (!selectedBeatmap) {
      onNotify(t('inject.songs_select_first'), 'warn')
      return
    }
    selectTarget(selectedBeatmap)
  }

  /* ------------------------------ Export / undo ---------------------------- */
  const doExport = async () => {
    if (!pattern || !workingRaw.trim()) {
      onNotify(t('export_inject.need_pattern'), 'warn')
      return
    }
    if (!targetPath.trim()) {
      onNotify(t('export_inject.pick_first'), 'warn')
      return
    }
    if (!timestampParsed) {
      onNotify(t('export_inject.timestamp_invalid'), 'warn')
      return
    }
    if (exporting || undoing) return
    setExporting(true)
    try {
      const res = await callApi<ExportInjectResult>('export_inject_osu', {
        path: targetPath.trim(),
        hit_objects: workingRaw,
        target_ms: timestampParsed.ms,
        force_new_combo_first: forceNewCombo,
      })
      onUpdateSettings({
        last_export_timestamp_ms: timestampParsed.ms,
        last_export_osu_path: res.target_path || targetPath.trim(),
        export_force_new_combo: forceNewCombo,
      })
      setBackupAvailable(true)
      setTargetMissing(false)
      setPreviewNonce((n) => n + 1)
      const file = res.file_name || fileBaseName(res.target_path || targetPath)
      const backupText =
        res.backup_created && res.backup_path
          ? t('export_inject.toast_backup', { backup: res.backup_path })
          : t('export_inject.toast_no_backup')
      onNotify(
        t('export_inject.toast_success', {
          count: res.injected_count ?? res.inject_count ?? 0,
          file,
          replaced: res.replaced_count ?? 0,
          backup: backupText,
          reminder: t('export_inject.reminder'),
        }),
        'ok',
      )
    } catch (err) {
      notifyError(err)
    } finally {
      setExporting(false)
    }
  }

  const handleExportClick = () => {
    if (exporting || undoing) return
    if (!pattern || !workingRaw.trim()) {
      onNotify(t('export_inject.need_pattern'), 'warn')
      return
    }
    if (!targetPath.trim()) {
      onNotify(t('export_inject.pick_first'), 'warn')
      return
    }
    if (!timestampParsed) {
      onNotify(t('export_inject.timestamp_invalid'), 'warn')
      return
    }
    const replaced = preview?.replaced_count ?? 0
    if (replaced > 0) {
      onRequestConfirm({
        title: t('export_inject.confirm_title'),
        message: t('export_inject.confirm_replace', {
          replaced,
          count: preview?.inject_count ?? patternCount,
          start: preview?.formatted_start || timestampParsed.formatted,
          end: preview?.formatted_end || timestampParsed.formatted,
        }),
        confirmLabel: t('export_inject.confirm_btn'),
        danger: true,
        onConfirm: () => {
          void doExport()
        },
      })
      return
    }
    void doExport()
  }

  const handleUndo = async () => {
    if (exporting || undoing) return
    if (!targetPath.trim()) {
      onNotify(t('export_inject.undo_none'), 'warn')
      return
    }
    setUndoing(true)
    try {
      const res = await callApi<{
        restored: boolean
        target_path: string
        backup_path: string
        file_name: string
      }>('undo_last_inject', { path: targetPath.trim() })
      setBackupAvailable(false)
      setPreviewNonce((n) => n + 1)
      onNotify(
        t('export_inject.undo_success', {
          file: res.file_name || fileBaseName(res.target_path || targetPath),
        }),
        'ok',
      )
    } catch (err) {
      notifyError(err)
    } finally {
      setUndoing(false)
    }
  }

  const sectionClass = 'border border-border bg-surface-alt p-2 space-y-2'
  const sectionStyle = { borderRadius: 'var(--radius-sm)' }
  const busy = exporting || undoing
  const canExport =
    !busy &&
    !picking &&
    Boolean(pattern) &&
    Boolean(workingRaw.trim()) &&
    Boolean(targetPath.trim()) &&
    Boolean(timestampParsed) &&
    Boolean(preview) &&
    !previewLoading

  return (
    <div className="space-y-3">
      {/* 0. Current pattern */}
      <section className={sectionClass} style={sectionStyle}>
        <h3 className="section-title !mb-0">{t('export_inject.section_pattern')}</h3>
        {pattern ? (
          <>
            <div className="truncate text-xs font-medium text-text" title={pattern.title}>
              {pattern.title}
            </div>
            <div className="font-mono text-[11px] text-text-muted">
              {t('export_inject.hit_count', { count: patternCount })}
            </div>
          </>
        ) : (
          <div className="text-[11px] text-text-dim">{t('export_inject.no_pattern')}</div>
        )}
      </section>

      {/* 1. Target .osu */}
      <section className={sectionClass} style={sectionStyle}>
        <h3 className="section-title !mb-0">{t('export_inject.section_target')}</h3>
        <div className="flex items-center gap-2">
          <button type="button" className="btn shrink-0" onClick={() => void handlePickOsu()} disabled={busy || picking}>
            {t('export_inject.pick_osu')}
          </button>
          <span className="min-w-0 truncate text-[11px] text-text-muted" title={targetPath}>
            {targetPath ? fileBaseName(targetPath) : t('export_inject.no_target')}
          </span>
        </div>
        {targetPath ? (
          <div className="truncate font-mono text-[10px] text-text-dim" title={targetPath}>
            {targetPath}
          </div>
        ) : null}
        {targetMissing && targetPath ? (
          <div className="break-all text-[11px] text-warn">
            {t('export_inject.target_missing', { path: targetPath })}
          </div>
        ) : null}

        <div className="space-y-2 border-t border-border pt-2">
          <h4 className="section-title !mb-0">{t('export_inject.section_songs')}</h4>
          <input
            type="text"
            className="input font-mono text-[10px]"
            placeholder={t('export_inject.songs_placeholder')}
            value={songsDir}
            onChange={(e) => setSongsDir(e.target.value)}
          />
          <button
            type="button"
            className="btn btn-soft w-full"
            onClick={() => void handleScanSongs()}
            disabled={scanning || busy}
          >
            {scanning ? t('export_inject.songs_scanning') : t('export_inject.songs_scan')}
          </button>
          {beatmaps ? (
            <>
              <div className="text-[11px] text-text-muted">
                {t('export_inject.songs_found', { count: beatmaps.length })}
              </div>
              <input
                type="search"
                className="input"
                placeholder={t('export_inject.songs_search')}
                value={songsSearch}
                onChange={(e) => setSongsSearch(e.target.value)}
              />
              <select
                className="select font-mono text-[10px]"
                size={6}
                value={selectedBeatmap}
                onChange={(e) => setSelectedBeatmap(e.target.value)}
                onDoubleClick={handleUseBeatmap}
                aria-label={t('export_inject.songs_select')}
              >
                {filteredBeatmaps.map((b) => (
                  <option key={b.path} value={b.path}>
                    {b.display_name}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="btn w-full"
                onClick={handleUseBeatmap}
                disabled={busy || !selectedBeatmap}
              >
                {t('export_inject.songs_use')}
              </button>
            </>
          ) : null}
        </div>
      </section>

      {/* 2. Timestamp */}
      <section className={sectionClass} style={sectionStyle}>
        <h3 className="section-title !mb-0">{t('export_inject.section_timestamp')}</h3>
        <label className="block">
          <span className="label">{t('export_inject.timestamp_label')}</span>
          <input
            type="text"
            className="input font-mono"
            placeholder={t('export_inject.timestamp_placeholder')}
            value={timestampText}
            onChange={(e) => setTimestampText(e.target.value)}
            disabled={busy}
          />
        </label>
        {timestampParsed ? (
          <div className="font-mono text-[11px] text-accent">
            {timestampParsed.formatted} = {timestampParsed.ms} ms
          </div>
        ) : timestampInvalid ? (
          <div className="text-[11px] text-danger">{t('export_inject.timestamp_invalid')}</div>
        ) : (
          <div className="text-[10px] leading-snug text-text-dim">{t('export_inject.timestamp_hint')}</div>
        )}
      </section>

      {/* 3. Options & preview */}
      <section className={sectionClass} style={sectionStyle}>
        <h3 className="section-title !mb-0">{t('export_inject.section_options')}</h3>
        <label className="flex cursor-pointer items-center gap-2 text-[11px] text-text-muted">
          <input
            type="checkbox"
            className="themed-check"
            checked={forceNewCombo}
            onChange={(e) => onUpdateSettings({ export_force_new_combo: e.target.checked })}
            disabled={busy}
          />
          {t('export_inject.force_nc')}
        </label>

        {previewLoading ? (
          <div className="text-[11px] text-text-muted">{t('export_inject.preview_hint')}</div>
        ) : null}

        {preview ? (
          <div className="space-y-1.5">
            <dl className="grid grid-cols-[1fr_auto] gap-x-2 gap-y-1 text-[11px]">
              <dt className="text-text-muted">{t('export_inject.preview_start')}</dt>
              <dd className="text-right font-mono text-text">{preview.formatted_start}</dd>
              <dt className="text-text-muted">{t('export_inject.preview_end')}</dt>
              <dd className="text-right font-mono text-text">{preview.formatted_end}</dd>
              <dt className="text-text-muted">{t('export_inject.preview_inject')}</dt>
              <dd className="text-right font-mono text-text">{preview.inject_count}</dd>
              <dt className="text-text-muted">{t('export_inject.preview_replace')}</dt>
              <dd
                className={`text-right font-mono font-semibold ${
                  preview.replaced_count > 0 ? 'text-warn' : 'text-ok'
                }`}
              >
                {preview.replaced_count}
              </dd>
            </dl>
            {preview.replaced_count > 0 ? (
              <div className="text-[11px] leading-snug text-warn">
                {t('export_inject.preview_replace_warn', {
                  count: preview.replaced_count,
                  start: preview.formatted_start,
                  end: preview.formatted_end,
                })}
              </div>
            ) : null}
          </div>
        ) : previewError ? (
          <div className="break-words text-[11px] text-danger">
            {t('export_inject.preview_error', { msg: previewError })}
          </div>
        ) : (
          <div className="text-[10px] leading-snug text-text-dim">{t('export_inject.preview_hint')}</div>
        )}

        <div className="space-y-1.5">
          <button
            type="button"
            className="btn btn-primary w-full"
            onClick={handleExportClick}
            disabled={!canExport}
          >
            {exporting ? t('export_inject.exporting') : t('export_inject.export_btn')}
          </button>
          <button
            type="button"
            className="btn w-full"
            onClick={() => void handleUndo()}
            disabled={busy || !targetPath.trim() || !backupAvailable}
          >
            {undoing ? t('export_inject.undoing') : t('export_inject.undo_btn')}
          </button>
        </div>
      </section>
    </div>
  )
}

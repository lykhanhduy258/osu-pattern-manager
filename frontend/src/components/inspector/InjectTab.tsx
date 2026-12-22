import { useEffect, useMemo, useState, type RefObject } from 'react'
import type {
  BeatmapEntry,
  CanvasHandle,
  CreatePatternPayload,
  LoadedOsuMeta,
  OverlapIssue,
  Pattern,
} from '../../types'
import { callApi } from '../../lib/api'
import { useI18n } from '../../lib/i18n'

interface ExtractRangeResult {
  hit_objects: string
  count: number
}

interface ExtractClipboardResult extends ExtractRangeResult {
  bpm: number | null
  cs: number
  source_map: string
  start_ms: number
  kind?: string
  note?: string
}

interface OverlapResult {
  issues: OverlapIssue[]
  times: number[]
}

type InjectMode = 'replace_range' | 'append' | 'replace_all'

interface InjectResult {
  inserted_count: number
  backup_path?: string
  backup_created?: boolean
  target_path?: string
  output_path?: string
  mode?: InjectMode | string
  overlaps?: OverlapIssue[]
}

export interface ExtractedMeta {
  bpm?: number | null
  cs?: number
  source_map?: string
}

interface InjectTabProps {
  pattern: Pattern | null
  patternId: string | null
  workingRaw: string
  canvasRef: RefObject<CanvasHandle | null>
  songsDirInitial: string
  onSongsDirPersist: (dir: string) => void
  onApplyMeta: (meta: ExtractedMeta) => void
  onCreatePattern: (payload: CreatePatternPayload) => Promise<Pattern | null>
  onNotify: (message: string, level?: 'info' | 'ok' | 'warn' | 'error') => void
  autoWatch: boolean
  onAutoWatchChange: (enabled: boolean) => void
  clipboardHint: string
}

function fileBaseName(path: string): string {
  const parts = path.split(/[\\/]/)
  return parts[parts.length - 1] || 'beatmap.osu'
}

export function InjectTab(props: InjectTabProps) {
  const {
    pattern,
    patternId,
    workingRaw,
    canvasRef,
    songsDirInitial,
    onSongsDirPersist,
    onApplyMeta,
    onCreatePattern,
    onNotify,
    autoWatch,
    onAutoWatchChange,
    clipboardHint,
  } = props
  const { t } = useI18n()

  const [osuMeta, setOsuMeta] = useState<LoadedOsuMeta | null>(null)
  const [rangeStart, setRangeStart] = useState('')
  const [rangeEnd, setRangeEnd] = useState('')
  const [songsDir, setSongsDir] = useState(songsDirInitial)
  const [scanning, setScanning] = useState(false)
  const [beatmaps, setBeatmaps] = useState<BeatmapEntry[] | null>(null)
  const [songsSearch, setSongsSearch] = useState('')
  const [selectedBeatmap, setSelectedBeatmap] = useState('')
  const [overlapIssues, setOverlapIssues] = useState<OverlapIssue[] | null>(null)
  const [injectMode, setInjectMode] = useState<InjectMode>('replace_range')
  const [busy, setBusy] = useState(false)
  const [injecting, setInjecting] = useState(false)

  const notifyError = (err: unknown) => {
    onNotify(t('toast.error_log', { msg: err instanceof Error ? err.message : String(err) }), 'error')
  }

  const modeLabel = (mode: string | undefined): string => {
    switch (mode) {
      case 'append':
        return t('inject.mode_append')
      case 'replace_all':
        return t('inject.mode_replace_all')
      default:
        return t('inject.mode_replace_range')
    }
  }

  // Reset per-pattern transient state
  useEffect(() => {
    setOverlapIssues(null)
    canvasRef.current?.setOverlapTimes([])
  }, [patternId, canvasRef])

  const filteredBeatmaps = useMemo(() => {
    if (!beatmaps) return []
    const q = songsSearch.trim().toLowerCase()
    const list = q
      ? beatmaps.filter((b) => b.search_blob.includes(q) || b.display_name.toLowerCase().includes(q))
      : beatmaps
    return list.slice(0, 150)
  }, [beatmaps, songsSearch])

  const metaLabel = (meta: LoadedOsuMeta): string => {
    const base = `${meta.artist || ''} - ${meta.title || fileBaseName(meta.path)}`.trim()
    return `${base}${meta.version ? ` [${meta.version}]` : ''}`
  }

  /* ------------------------------ .osu section ---------------------------- */
  const applyLoadedMeta = (meta: LoadedOsuMeta) => {
    setOsuMeta(meta)
    setRangeStart(String(meta.start_ms ?? ''))
    setRangeEnd(String(meta.end_ms ?? ''))
    setOverlapIssues(null)
    canvasRef.current?.setOverlapTimes([])
  }

  const handlePickOsu = async () => {
    setBusy(true)
    try {
      const meta = await callApi<LoadedOsuMeta | null>('pick_osu_file')
      // null/empty means the user closed the native dialog: end quietly.
      if (meta) applyLoadedMeta(meta)
    } catch (err) {
      notifyError(err)
    } finally {
      setBusy(false)
    }
  }

  const loadOsuPath = async (path: string) => {
    if (!path) {
      onNotify(t('inject.songs_select_first'), 'warn')
      return
    }
    setBusy(true)
    try {
      const meta = await callApi<LoadedOsuMeta>('load_osu_file', { path })
      applyLoadedMeta(meta)
    } catch (err) {
      notifyError(err)
    } finally {
      setBusy(false)
    }
  }

  const deliverExtracted = async (
    raw: string,
    count: number,
    meta: ExtractedMeta | null,
    mapName: string,
    mode: 'current-or-new' | 'current' | 'new',
  ): Promise<boolean> => {
    if (!raw.trim() || count <= 0) {
      onNotify(t('toast.error', { msg: t('canvas.empty').split('\n')[0] }), 'warn')
      return false
    }
    const asNew = mode === 'new' || !pattern
    if (asNew) {
      const title = `${mapName || 'Extracted'} (${count} obj)`.slice(0, 90)
      const created = await onCreatePattern({
        title,
        hit_objects: raw,
        bpm: meta?.bpm ?? null,
        cs: meta?.cs ?? 4,
        tags: ['extracted'],
        folder: '',
        source_map: meta?.source_map || '',
        notes: `Extracted from ${mapName || 'beatmap'}`,
        before_hit_objects: '',
      })
      if (created) {
        onNotify(t('toast.extracted', { count, map: mapName || 'beatmap' }), 'ok')
        return true
      }
      return false
    }
    canvasRef.current?.commitObjects(raw, true)
    if (meta) onApplyMeta(meta)
    setOverlapIssues(null)
    canvasRef.current?.setOverlapTimes([])
    onNotify(t('toast.extracted', { count, map: mapName || 'beatmap' }), 'ok')
    return true
  }

  const rangeMeta = (): ExtractedMeta => ({
    bpm: osuMeta?.bpm ?? null,
    cs: osuMeta?.cs ?? 4,
    source_map: osuMeta?.source_map || '',
  })

  const handleExtractCurrent = async () => {
    if (!osuMeta?.content) {
      onNotify(t('inject.no_file'), 'warn')
      return
    }
    setBusy(true)
    try {
      const res = await callApi<ExtractRangeResult>('extract_range', {
        content: osuMeta.content,
        start_ms: rangeStart.trim() === '' ? null : Number(rangeStart),
        end_ms: rangeEnd.trim() === '' ? null : Number(rangeEnd),
      })
      await deliverExtracted(res.hit_objects, res.count, rangeMeta(), metaLabel(osuMeta), 'current-or-new')
    } catch (err) {
      notifyError(err)
    } finally {
      setBusy(false)
    }
  }

  const handleExtractNew = async () => {
    if (!osuMeta?.content) {
      onNotify(t('inject.no_file'), 'warn')
      return
    }
    setBusy(true)
    try {
      const res = await callApi<ExtractRangeResult>('extract_range', {
        content: osuMeta.content,
        start_ms: rangeStart.trim() === '' ? null : Number(rangeStart),
        end_ms: rangeEnd.trim() === '' ? null : Number(rangeEnd),
      })
      await deliverExtracted(res.hit_objects, res.count, rangeMeta(), metaLabel(osuMeta), 'new')
    } catch (err) {
      notifyError(err)
    } finally {
      setBusy(false)
    }
  }

  /* ---------------------------- Clipboard section -------------------------- */
  const handleImportClipboard = async () => {
    setBusy(true)
    try {
      const res = await callApi<ExtractClipboardResult>('extract_clipboard', {
        content: osuMeta?.content || '',
        editor_text: '',
      })
      const hasContent = Boolean(osuMeta?.content)
      const meta: ExtractedMeta | null = hasContent
        ? {
            bpm: res.bpm ?? osuMeta?.bpm ?? null,
            cs: res.cs || osuMeta?.cs || 4,
            source_map: res.source_map || osuMeta?.source_map || '',
          }
        : null
      const mapName = hasContent && res.kind !== 'hitobjects' ? metaLabel(osuMeta as LoadedOsuMeta) : 'Clipboard'
      await deliverExtracted(res.hit_objects, res.count, meta, mapName, 'current-or-new')
    } catch (err) {
      notifyError(err)
    } finally {
      setBusy(false)
    }
  }

  /* ------------------------------ Songs section ---------------------------- */
  const handleDetectSongs = async () => {
    try {
      const dir = await callApi<string>('detect_songs_dir')
      if (dir) {
        setSongsDir(dir)
        onSongsDirPersist(dir)
      } else {
        onNotify(t('toast.songs_not_found'), 'warn')
      }
    } catch (err) {
      notifyError(err)
    }
  }

  const handleBrowseSongs = async () => {
    try {
      const dir = await callApi<string>('pick_folder')
      if (dir) {
        setSongsDir(dir)
        onSongsDirPersist(dir)
      }
    } catch (err) {
      notifyError(err)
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

  /* ------------------------- Overlap + inject section ---------------------- */
  const handleCheckOverlaps = async () => {
    if (!osuMeta?.content) {
      onNotify(t('inject.no_file'), 'warn')
      return
    }
    setBusy(true)
    try {
      const res = await callApi<OverlapResult>('check_overlaps', {
        content: osuMeta.content,
        hit_objects: workingRaw,
      })
      setOverlapIssues(res.issues || [])
      canvasRef.current?.setOverlapTimes(res.times || [])
    } catch (err) {
      notifyError(err)
    } finally {
      setBusy(false)
    }
  }

  const notifyInjectSuccess = (res: InjectResult, fallbackPath: string) => {
    const target = res.target_path || res.output_path || fallbackPath
    const fileName = fileBaseName(target)
    const modeText = modeLabel(res.mode || injectMode)
    const backupText = res.backup_created && res.backup_path
      ? t('toast.injected_backup', { backup: res.backup_path })
      : t('toast.injected_no_backup')
    onNotify(
      t('toast.injected_detail', {
        count: res.inserted_count,
        file: fileName,
        mode: modeText,
        backup: backupText,
      }),
      'ok',
    )
  }

  /** Resolve a target .osu; if none is loaded yet, open the native picker. */
  const ensureOsuTarget = async (): Promise<LoadedOsuMeta | null> => {
    if (osuMeta?.path) return osuMeta
    const picked = await callApi<LoadedOsuMeta | null>('pick_osu_file')
    if (!picked) return null // user cancelled the dialog
    applyLoadedMeta(picked)
    return picked
  }

  const handleInjectDisk = async () => {
    if (injecting || busy) return
    if (!workingRaw.trim()) {
      onNotify(t('toast.error', { msg: t('canvas.empty').split('\n')[0] }), 'warn')
      return
    }
    setInjecting(true)
    setBusy(true)
    try {
      const target = await ensureOsuTarget()
      if (!target?.path) return // cancelled picker: end quietly
      const res = await callApi<InjectResult>('inject_to_beatmap', {
        path: target.path,
        hit_objects: workingRaw,
        mode: injectMode,
        replace_range: injectMode === 'replace_range',
      })
      notifyInjectSuccess(res, target.path)
      if (res.overlaps && res.overlaps.length) {
        onNotify(t('inject.overlap_found', { count: res.overlaps.length }), 'warn')
      }
      canvasRef.current?.setOverlapTimes([])
      setOverlapIssues(null)
      // Reload the updated .osu so follow-up operations use the new content
      try {
        const fresh = await callApi<LoadedOsuMeta>('load_osu_file', { path: target.path })
        setOsuMeta(fresh)
      } catch (reloadErr) {
        onNotify(
          t('toast.error_log', { msg: reloadErr instanceof Error ? reloadErr.message : String(reloadErr) }),
          'warn',
        )
      }
    } catch (err) {
      notifyError(err)
    } finally {
      setInjecting(false)
      setBusy(false)
    }
  }

  const handleInjectCopy = async () => {
    if (injecting || busy) return
    if (!workingRaw.trim()) {
      onNotify(t('toast.error', { msg: t('canvas.empty').split('\n')[0] }), 'warn')
      return
    }
    setInjecting(true)
    setBusy(true)
    try {
      let source = osuMeta
      if (!source?.content) {
        source = await ensureOsuTarget()
        if (!source?.content) return // cancelled picker
      }
      const base = fileBaseName(source.path || 'beatmap.osu').replace(/\.osu$/i, '')
      const outPath = await callApi<string>('pick_save_path', {
        default_name: `${base}_patched.osu`,
        file_types: ['osu Beatmap (*.osu)'],
      })
      if (!outPath) return // cancelled save dialog
      const res = await callApi<InjectResult>('inject_to_beatmap', {
        output_path: outPath,
        content: source.content,
        hit_objects: workingRaw,
        mode: injectMode,
        replace_range: injectMode === 'replace_range',
      })
      notifyInjectSuccess(res, outPath)
      canvasRef.current?.setOverlapTimes([])
      setOverlapIssues(null)
    } catch (err) {
      notifyError(err)
    } finally {
      setInjecting(false)
      setBusy(false)
    }
  }

  const sectionClass = 'border border-border bg-surface-alt p-2 space-y-2'
  const sectionStyle = { borderRadius: 'var(--radius-sm)' }

  return (
    <div className="space-y-3">
      {/* 1. .osu load / extract */}
      <section className={sectionClass} style={sectionStyle}>
        <h3 className="section-title !mb-0">{t('inject.section_osu')}</h3>
        <div className="flex items-center gap-2">
          <button type="button" className="btn shrink-0" onClick={handlePickOsu} disabled={busy}>
            {busy ? t('inject.loading') : t('inject.pick_osu')}
          </button>
          <span className="min-w-0 truncate text-[11px] text-text-muted" title={osuMeta ? osuMeta.path : ''}>
            {osuMeta ? metaLabel(osuMeta) : t('inject.no_file')}
          </span>
        </div>
        {osuMeta ? (
          <div className="truncate font-mono text-[10px] text-text-dim" title={osuMeta.path}>
            {osuMeta.path}
          </div>
        ) : null}
        <div className="field-row">
          <label className="block">
            <span className="label">{t('inject.start_ms')}</span>
            <input
              type="number"
              className="input font-mono"
              value={rangeStart}
              onChange={(e) => setRangeStart(e.target.value)}
              disabled={!osuMeta}
            />
          </label>
          <label className="block">
            <span className="label">{t('inject.end_ms')}</span>
            <input
              type="number"
              className="input font-mono"
              value={rangeEnd}
              onChange={(e) => setRangeEnd(e.target.value)}
              disabled={!osuMeta}
            />
          </label>
        </div>
        <div className="field-row">
          <button type="button" className="btn btn-primary" onClick={handleExtractCurrent} disabled={busy || !osuMeta}>
            {t('inject.extract_btn')}
          </button>
          <button type="button" className="btn" onClick={handleExtractNew} disabled={busy || !osuMeta}>
            {t('inject.extract_new_btn')}
          </button>
        </div>
      </section>

      {/* 2. Clipboard watcher */}
      <section className={sectionClass} style={sectionStyle}>
        <h3 className="section-title !mb-0">{t('inject.section_clip')}</h3>
        <label className="flex cursor-pointer items-center gap-2 text-[11px] text-text-muted">
          <input
            type="checkbox"
            className="themed-check"
            checked={autoWatch}
            onChange={(e) => onAutoWatchChange(e.target.checked)}
          />
          {t('inject.auto_watch')}
        </label>
        <div className="max-h-24 break-all whitespace-pre-wrap font-mono text-[10px] text-text-dim">
          {clipboardHint ? t('inject.clip_detected', { text: clipboardHint }) : t('inject.clip_idle')}
        </div>
        <button type="button" className="btn w-full" onClick={handleImportClipboard} disabled={busy}>
          {t('inject.import_clip')}
        </button>
      </section>

      {/* 3. Songs scanning */}
      <section className={sectionClass} style={sectionStyle}>
        <h3 className="section-title !mb-0">{t('inject.section_songs')}</h3>
        <input
          type="text"
          className="input font-mono text-[10px]"
          placeholder={t('inject.songs_dir_placeholder')}
          value={songsDir}
          onChange={(e) => setSongsDir(e.target.value)}
        />
        <div className="grid grid-cols-3 gap-1.5">
          <button type="button" className="btn" onClick={handleDetectSongs}>
            {t('inject.songs_detect')}
          </button>
          <button type="button" className="btn" onClick={handleBrowseSongs}>
            {t('inject.songs_browse')}
          </button>
          <button type="button" className="btn btn-soft" onClick={handleScanSongs} disabled={scanning}>
            {t('inject.songs_scan')}
          </button>
        </div>
        {scanning ? (
          <div className="text-[11px] text-text-muted">{t('inject.songs_scanning', { count: '…' })}</div>
        ) : null}
        {beatmaps ? (
          <>
            <div className="text-[11px] text-text-muted">
              {t('inject.songs_found', { count: beatmaps.length })}
            </div>
            <input
              type="search"
              className="input"
              placeholder={t('inject.songs_search')}
              value={songsSearch}
              onChange={(e) => setSongsSearch(e.target.value)}
            />
            <select
              className="select font-mono text-[10px]"
              size={7}
              value={selectedBeatmap}
              onChange={(e) => setSelectedBeatmap(e.target.value)}
              onDoubleClick={() => void loadOsuPath(selectedBeatmap)}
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
              onClick={() => void loadOsuPath(selectedBeatmap)}
              disabled={busy || !selectedBeatmap}
            >
              {t('inject.songs_load')}
            </button>
          </>
        ) : null}
      </section>

      {/* 4. Overlap + inject */}
      <section className={sectionClass} style={sectionStyle}>
        <h3 className="section-title !mb-0">{t('inject.section_overlap')}</h3>
        <button
          type="button"
          className="btn w-full"
          onClick={handleCheckOverlaps}
          disabled={busy || !osuMeta || !workingRaw.trim()}
        >
          {t('inject.check_overlap')}
        </button>
        {overlapIssues ? (
          overlapIssues.length === 0 ? (
            <div className="text-[11px] text-ok">{t('inject.overlap_none')}</div>
          ) : (
            <div className="space-y-1">
              <div className="text-[11px] text-warn">
                {t('inject.overlap_found', { count: overlapIssues.length })}
              </div>
              <ul className="max-h-32 space-y-0.5 overflow-y-auto font-mono text-[10px] text-text-muted">
                {overlapIssues.map((issue, idx) => (
                  <li key={idx} className={issue.severity === 'error' ? 'text-danger' : 'text-warn'}>
                    [{issue.severity}] {issue.message}
                  </li>
                ))}
              </ul>
            </div>
          )
        ) : null}
        <label className="block">
          <span className="label">{t('inject.mode_label')}</span>
          <select
            className="select"
            value={injectMode}
            onChange={(e) => setInjectMode(e.target.value as InjectMode)}
            disabled={busy}
          >
            <option value="replace_range">{t('inject.mode_replace_range')}</option>
            <option value="append">{t('inject.mode_append')}</option>
            <option value="replace_all">{t('inject.mode_replace_all')}</option>
          </select>
        </label>
        <div className="space-y-1.5">
          <button
            type="button"
            className="btn btn-primary w-full"
            onClick={handleInjectDisk}
            disabled={busy || injecting}
            title={t('inject.inject_disk_hint')}
          >
            {injecting ? t('inject.injecting') : t('inject.inject_disk')}
          </button>
          <button
            type="button"
            className="btn w-full"
            onClick={handleInjectCopy}
            disabled={busy || injecting}
          >
            {injecting ? t('inject.injecting') : t('inject.inject_copy')}
          </button>
        </div>
      </section>
    </div>
  )
}

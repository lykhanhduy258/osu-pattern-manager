import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type {
  BootstrapData,
  CanvasHandle,
  CanvasPrefs,
  ClipboardPayload,
  ClipboardPollResult,
  CreatePatternPayload,
  LoadedSkinData,
  LocaleCatalog,
  Pattern,
  Preset,
  Settings,
  SkinsInfo,
  SystemInfo,
} from './types'
import { apiErrorCode, callApi } from './lib/api'
import { I18nContext, makeTranslator } from './lib/i18n'
import { applyScale, applyTheme, resolveIsLite } from './lib/theme'
import { hitsound } from './lib/audio'
import {
  clearTintCache,
  getSkinRevision,
  prepareTintedSprites,
  resolveAppliedComboPalette,
  setActiveSkinFromLoaded,
  type ActiveSkin,
} from './lib/skin'
import { useToast } from './components/Toast'
import { TopBar } from './components/TopBar'
import {
  ALL_FOLDER,
  EMPTY_FILTERS,
  Sidebar,
  matchesFilters,
  type SidebarFilters,
} from './components/Sidebar'
import PatternCanvas from './components/PatternCanvas'
import InspectorPanel, { type InspectorHandle } from './components/InspectorPanel'
import type { TimestampRequest } from './components/inspector/ExportInjectTab'
import { SettingsModal } from './components/SettingsModal'
import { ClipboardBanner } from './components/ClipboardBanner'
import {
  ConfirmDialog,
  ExportDialog,
  ImportDialog,
  Lightbox,
  NewPatternDialog,
  PresetsDialog,
  PromptDialog,
  type ConfirmState,
  type ExportRequest,
  type NewPatternDraft,
  type PromptState,
} from './components/Dialogs'

type ActiveDialog = null | 'new' | 'presets' | 'export' | 'import'

declare global {
  interface Window {
    __ospmClipboard?: (payload: ClipboardPayload) => void
  }
}

function nowHHMM(): string {
  const d = new Date()
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

function errorText(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

function normalizeSkinsInfo(raw: SkinsInfo | null | undefined): SkinsInfo {
  const source = raw && typeof raw === 'object' ? raw : null
  const skins = source && Array.isArray(source.skins) ? source.skins : []
  return {
    skins_dir: String(source && source.skins_dir ? source.skins_dir : ''),
    auto_detected: Boolean(source && source.auto_detected),
    skins: skins.filter((item) => item && typeof item.name === 'string'),
  }
}

export default function App() {
  const { notify } = useToast()

  /* ------------------------------ Core state ------------------------------ */
  const [ready, setReady] = useState(false)
  const [fatal, setFatal] = useState('')
  const [catalogs, setCatalogs] = useState<Record<string, LocaleCatalog>>({})
  const [settings, setSettings] = useState<Settings | null>(null)
  const [patterns, setPatterns] = useState<Pattern[]>([])
  const [systemInfo, setSystemInfo] = useState<SystemInfo>({ is_low_spec: false, cpu_threads: 0, ram_gb: null })
  const [presets, setPresets] = useState<Preset[]>([])
  const [appVersion, setAppVersion] = useState('')

  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [workingRaw, setWorkingRaw] = useState('')
  const [liveMeta, setLiveMeta] = useState<{ bpm?: number | null; cs?: number } | null>(null)
  const [inspectorDirty, setInspectorDirty] = useState(false)
  const [savedAt, setSavedAt] = useState('')
  const [busy, setBusy] = useState(false)

  /* ----------------------------- Library state ---------------------------- */
  const [searchTerm, setSearchTerm] = useState('')
  const [filters, setFilters] = useState<SidebarFilters>(EMPTY_FILTERS)

  /* ------------------------------ UI overlays ----------------------------- */
  const [dialog, setDialog] = useState<ActiveDialog>(null)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [lightbox, setLightbox] = useState<{ url: string; title?: string } | null>(null)
  const [prompt, setPrompt] = useState<PromptState | null>(null)
  const [confirm, setConfirm] = useState<ConfirmState | null>(null)
  const [clipboardPayload, setClipboardPayload] = useState<ClipboardPayload | null>(null)
  const [clipboardBusy, setClipboardBusy] = useState(false)
  const [timestampRequest, setTimestampRequest] = useState<TimestampRequest | null>(null)

  /* ------------------------------ Custom skin ------------------------------ */
  const [activeSkin, setActiveSkin] = useState<ActiveSkin | null>(null)
  const [skinRevision, setSkinRevision] = useState(0)
  const [skinsInfo, setSkinsInfo] = useState<SkinsInfo>({ skins_dir: '', auto_detected: false, skins: [] })
  const [skinBusy, setSkinBusy] = useState(false)
  const [skinActionBusy, setSkinActionBusy] = useState(false)

  /* --------------------------------- Refs --------------------------------- */
  const canvasRef = useRef<CanvasHandle | null>(null)
  const inspectorRef = useRef<InspectorHandle | null>(null)
  const workingRawRef = useRef(workingRaw)
  workingRawRef.current = workingRaw
  const settingsRef = useRef<Settings | null>(settings)
  settingsRef.current = settings
  const patternsRef = useRef<Pattern[]>(patterns)
  patternsRef.current = patterns
  const selectedIdRef = useRef<string | null>(selectedId)
  selectedIdRef.current = selectedId
  const settingsSaveTimer = useRef(0)
  const settingsHydratedRef = useRef(false)
  const lastClipboardIdRef = useRef('')

  /* ------------------------------- Bootstrap ------------------------------ */
  useEffect(() => {
    let cancelled = false
    callApi<BootstrapData>('get_bootstrap')
      .then((data) => {
        if (cancelled) return
        setCatalogs(data.locales || {})
        setSettings(data.settings)
        setSystemInfo(data.system_info || { is_low_spec: false, cpu_threads: 0, ram_gb: null })
        setPresets(data.presets || [])
        setPatterns(data.patterns || [])
        setAppVersion(data.app_version || '')
        const first = (data.patterns || [])[0]
        if (first) {
          setSelectedId(String(first.id))
          setWorkingRaw(String(first.hit_objects || ''))
        }
        setReady(true)
      })
      .catch((err) => {
        if (cancelled) return
        setFatal(errorText(err))
      })
    return () => {
      cancelled = true
    }
  }, [])

  /* ------------------------------ Derived -------------------------------- */
  const lang = String(settings?.language || 'vi').toLowerCase()
  const t = useMemo(() => makeTranslator(catalogs, lang), [catalogs, lang])
  const i18nValue = useMemo(() => ({ lang, t }), [lang, t])

  const isLite = resolveIsLite(String(settings?.performance_mode || 'auto'), Boolean(systemInfo.is_low_spec))
  const isDark = String(settings?.appearance_mode || 'Dark').toLowerCase() !== 'light'
  const selectedSkinName = String(settings?.selected_skin || '')
  const useSkinComboColors = settings?.use_skin_combo_colors !== false
  const skinsDir = String(settings?.skins_dir || '')
  const tRef = useRef(t)
  tRef.current = t
  const notifyRef = useRef(notify)
  notifyRef.current = notify
  const folders = useMemo<string[]>(
    () => (Array.isArray(settings?.folders) ? (settings?.folders as string[]) : []),
    [settings?.folders],
  )
  const activeFolder = String(settings?.active_folder || ALL_FOLDER)

  const selected = useMemo<Pattern | null>(
    () => patterns.find((p) => String(p.id) === String(selectedId)) ?? null,
    [patterns, selectedId],
  )

  const themeKey = `${settings?.appearance_mode || 'Dark'}|${settings?.accent || 'pink'}|${
    settings?.accent_custom_hex || ''
  }|${settings?.smooth_transitions !== false ? '1' : '0'}|${isLite ? 'lite' : 'normal'}`

  const prefs = useMemo<CanvasPrefs>(
    () => ({
      show_grid: settings?.show_grid !== false,
      show_flow: settings?.show_flow !== false,
      show_numbers: settings?.show_numbers !== false,
      show_spacing: Boolean(settings?.show_spacing),
      show_ghost: Boolean(settings?.show_ghost),
      snap_grid: Number.isFinite(Number(settings?.snap_grid)) ? Number(settings?.snap_grid) : 16,
    }),
    [settings?.show_grid, settings?.show_flow, settings?.show_numbers, settings?.show_spacing, settings?.show_ghost, settings?.snap_grid],
  )

  const tagOptions = useMemo(() => {
    const set = new Set<string>()
    for (const p of patterns) {
      for (const tg of p.tags || []) {
        const value = String(tg).trim().toLowerCase()
        if (value) set.add(value)
      }
    }
    return Array.from(set).sort((a, b) => a.localeCompare(b))
  }, [patterns])

  const filteredPatterns = useMemo(
    () => patterns.filter((p) => matchesFilters(p, activeFolder, searchTerm, filters)),
    [patterns, activeFolder, searchTerm, filters],
  )

  const filterKey = `${activeFolder}|${searchTerm}|${filters.tag}|${filters.type}|${filters.bpmMin}|${filters.bpmMax}|${
    filters.hasScreenshot ? '1' : '0'
  }`

  const dirty = Boolean(selected && (workingRaw !== String(selected.hit_objects || '') || inspectorDirty))

  const canvasBpm =
    liveMeta && liveMeta.bpm !== undefined ? liveMeta.bpm : selected?.bpm != null ? Number(selected.bpm) : null
  const canvasCs =
    liveMeta?.cs !== undefined
      ? liveMeta.cs
      : selected?.cs != null && Number.isFinite(Number(selected.cs))
        ? Number(selected.cs)
        : Number(settings?.default_cs ?? 4) || 4

  /* --------------------------- Theme application -------------------------- */
  useEffect(() => {
    if (!settings) return
    applyTheme({
      mode: isDark ? 'Dark' : 'Light',
      accent: String(settings.accent || 'pink'),
      customHex: String(settings.accent_custom_hex || ''),
      smoothTransitions: settings.smooth_transitions !== false,
      lite: isLite,
    })
    applyScale(String(settings.scale_mode || 'auto'))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    isDark,
    settings?.accent,
    settings?.accent_custom_hex,
    settings?.smooth_transitions,
    settings?.scale_mode,
    isLite,
  ])

  /* --------------------------- Settings persistence ----------------------- */
  useEffect(() => {
    if (!settings) return
    if (!settingsHydratedRef.current) {
      settingsHydratedRef.current = true
      return
    }
    window.clearTimeout(settingsSaveTimer.current)
    settingsSaveTimer.current = window.setTimeout(() => {
      const snapshot = settingsRef.current
      if (!snapshot) return
      callApi('save_settings', { settings: snapshot }).catch((err) => {
        notify(t('toast.error', { msg: errorText(err) }), 'error')
      })
    }, 260)
    return () => window.clearTimeout(settingsSaveTimer.current)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings])

  const updateSettings = useCallback((patch: Partial<Settings>) => {
    setSettings((prev) => (prev ? { ...prev, ...patch } : prev))
  }, [])
  const updateSettingsRef = useRef(updateSettings)
  updateSettingsRef.current = updateSettings

  /* ------------------------------ Custom skin ------------------------------ */
  // Load the osu!/Skins list once ready; the backend auto-detects an empty skins_dir.
  useEffect(() => {
    if (!ready) return
    let cancelled = false
    callApi<SkinsInfo>('get_skins_info')
      .then((info) => {
        if (cancelled) return
        const normalized = normalizeSkinsInfo(info)
        setSkinsInfo(normalized)
        if (normalized.skins_dir && normalized.skins_dir !== String(settingsRef.current?.skins_dir || '')) {
          updateSettingsRef.current({ skins_dir: normalized.skins_dir })
        }
      })
      .catch(() => {
        // The Settings modal still offers manual folder selection.
      })
    return () => {
      cancelled = true
    }
  }, [ready])

  // Tint cache must be rebuilt when the combo-color source or HD/Lite mode changes.
  useEffect(() => {
    clearTintCache()
    setSkinRevision(getSkinRevision())
  }, [useSkinComboColors, isLite])

  // Load the selected skin (startup, user switch, and HD/Lite reload on perf mode change).
  useEffect(() => {
    if (!ready || !settings) return
    let cancelled = false
    const name = selectedSkinName
    if (!name) {
      setSkinBusy(false)
      void setActiveSkinFromLoaded(null).then((active) => {
        if (cancelled) return
        setActiveSkin(active)
        setSkinRevision(getSkinRevision())
      })
      return () => {
        cancelled = true
      }
    }
    setSkinBusy(true)
    callApi<LoadedSkinData | null>('load_skin', { skin_name: name, prefer_hd: !isLite })
      .then((loaded) => {
        if (cancelled) return
        if (!loaded) {
          setSkinBusy(false)
          updateSettingsRef.current({ selected_skin: '' })
          notifyRef.current(tRef.current('toast.skin_not_found', { name }), 'warn')
          return
        }
        void setActiveSkinFromLoaded(loaded).then((active) => {
          if (cancelled) return
          setActiveSkin(active)
          setSkinRevision(getSkinRevision())
          setSkinBusy(false)
        })
      })
      .catch((err) => {
        if (cancelled) return
        setSkinBusy(false)
        const code = apiErrorCode(err)
        void setActiveSkinFromLoaded(null).then((active) => {
          if (cancelled) return
          setActiveSkin(active)
          setSkinRevision(getSkinRevision())
        })
        if (code === 'SKIN_NOT_FOUND') {
          updateSettingsRef.current({ selected_skin: '' })
          notifyRef.current(tRef.current('toast.skin_not_found', { name }), 'warn')
        } else {
          notifyRef.current(tRef.current('toast.error_log', { msg: errorText(err) }), 'error')
        }
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, selectedSkinName, isLite, skinsDir])

  // Warm the offscreen tint cache outside requestAnimationFrame.
  useEffect(() => {
    if (!activeSkin) return
    const palette = resolveAppliedComboPalette(activeSkin, useSkinComboColors)
    prepareTintedSprites(activeSkin, palette)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeSkin, useSkinComboColors, isLite, skinRevision])

  // Apply an auto-clipboard timestamp only after the user clicks the toast button.
  const applyDetectedTimestamp = useCallback(
    (ms: number, formatted: string) => {
      updateSettings({ last_export_timestamp_ms: ms })
      setTimestampRequest({ ms, formatted, nonce: Date.now() })
      notify(t('export_inject.timestamp_applied', { time: formatted }), 'ok')
    },
    [notify, t, updateSettings],
  )

  /* ------------------------------ Hitsounds ------------------------------- */
  useEffect(() => {
    hitsound.setEnabled(settings?.sound_enabled !== false)
    hitsound.setVolume(Number(settings?.sound_volume ?? 0.65))
  }, [settings?.sound_enabled, settings?.sound_volume])

  useEffect(() => {
    const unlock = () => hitsound.unlock()
    window.addEventListener('pointerdown', unlock, { once: true })
    window.addEventListener('keydown', unlock, { once: true })
    return () => {
      window.removeEventListener('pointerdown', unlock)
      window.removeEventListener('keydown', unlock)
    }
  }, [])

  /* ------------------------------- Helpers -------------------------------- */
  const notifyError = useCallback(
    (err: unknown) => {
      notify(t('toast.error', { msg: errorText(err) }), 'error')
    },
    [notify, t],
  )

  const selectPattern = useCallback(
    (id: string) => {
      const p = patternsRef.current.find((item) => String(item.id) === String(id))
      if (!p) return
      setSelectedId(String(p.id))
      setWorkingRaw(String(p.hit_objects || ''))
      setLiveMeta(null)
      setInspectorDirty(false)
      // Reset any stale per-pattern overlay in the inspector (it receives new ids via props).
    },
    [],
  )

  const handleWorkingRawChange = useCallback((raw: string) => {
    setWorkingRaw(raw)
  }, [])

  const handleApplyMeta = useCallback((meta: { bpm?: number | null; cs?: number; source_map?: string }) => {
    setLiveMeta((prev) => {
      const next: { bpm?: number | null; cs?: number } = { ...(prev || {}) }
      if (meta.bpm !== undefined) next.bpm = meta.bpm
      if (meta.cs !== undefined) next.cs = meta.cs
      return next
    })
  }, [])

  /* ----------------------------- Pattern CRUD ----------------------------- */
  const createPattern = useCallback(
    async (payload: CreatePatternPayload): Promise<Pattern | null> => {
      try {
        const res = await callApi<{ pattern: Pattern; duplicate_of: string; patterns: Pattern[] }>(
          'create_pattern',
          payload as unknown as Record<string, unknown>,
        )
        setPatterns(res.patterns || [])
        setSelectedId(String(res.pattern.id))
        setWorkingRaw(String(res.pattern.hit_objects || ''))
        setLiveMeta(null)
        setInspectorDirty(false)
        setSavedAt(nowHHMM())
        if (res.duplicate_of) {
          notify(t('toast.duplicate_warn', { title: res.duplicate_of }), 'warn')
        }
        return res.pattern
      } catch (err) {
        notifyError(err)
        return null
      }
    },
    [notify, notifyError, t],
  )

  /* ---------------------------- Auto Clipboard ---------------------------- */
  const autoWatch = Boolean(settings?.auto_watch_clipboard)

  const handleClipboardPayload = useCallback(
    (payload: ClipboardPayload | null | undefined) => {
      if (!payload || !payload.id) return
      if (lastClipboardIdRef.current === String(payload.id)) return
      lastClipboardIdRef.current = String(payload.id)
      if (payload.kind === 'timestamp_detected' && payload.timestamp_ms != null) {
        const ms = Number(payload.timestamp_ms)
        if (Number.isFinite(ms) && ms >= 0) {
          const formatted = String(payload.formatted || '')
          // Only show a Toast with an explicit action; nothing is applied or
          // persisted to settings until the user clicks "Dùng timestamp này".
          notify(t('clipboard.timestamp_toast', { time: formatted }), 'info', {
            label: t('clipboard.use_timestamp'),
            onClick: () => applyDetectedTimestamp(ms, formatted),
          })
          return
        }
      }
      setClipboardPayload(payload)
    },
    [applyDetectedTimestamp, notify, t],
  )

  const handleAutoWatchChange = useCallback(
    (enabled: boolean) => {
      updateSettings({ auto_watch_clipboard: enabled })
      if (!enabled) setClipboardPayload(null)
    },
    [updateSettings],
  )

  // Register the push handler used by Python's window.evaluate_js(...).
  useEffect(() => {
    const handler = (payload: ClipboardPayload) => handleClipboardPayload(payload)
    window.__ospmClipboard = handler
    return () => {
      if (window.__ospmClipboard === handler) window.__ospmClipboard = undefined
    }
  }, [handleClipboardPayload])

  // Toggle the single backend watcher thread (start/stop cleanly).
  useEffect(() => {
    if (!ready || !settings) return
    let cancelled = false
    callApi<boolean>('set_clipboard_watch', { enabled: autoWatch })
      .then(() => {
        if (cancelled || autoWatch) return
        setClipboardPayload(null)
      })
      .catch((err) => {
        if (!cancelled) notify(t('toast.error_log', { msg: errorText(err) }), 'error')
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoWatch, ready])

  // Low-frequency polling fallback if evaluate_js push is unavailable.
  useEffect(() => {
    if (!ready || !autoWatch) return
    let cancelled = false
    const poll = async () => {
      try {
        const res = await callApi<ClipboardPollResult>('poll_clipboard')
        if (!cancelled && res && res.payload) handleClipboardPayload(res.payload)
      } catch {
        // Transient poll errors should not spam toasts; push still works.
      }
    }
    const handle = window.setInterval(() => void poll(), 1200)
    return () => {
      cancelled = true
      window.clearInterval(handle)
    }
  }, [autoWatch, ready, handleClipboardPayload])

  const handleLoadClipboard = useCallback(
    async (payload: ClipboardPayload) => {
      const raw = payload.hit_objects || ''
      const count = Number(payload.count || 0)
      if (!raw.trim() || count <= 0) {
        notify(t('clipboard.nothing_to_load'), 'warn')
        return
      }
      setClipboardBusy(true)
      try {
        if (selectedIdRef.current) {
          if (canvasRef.current) {
            canvasRef.current.commitObjects(raw, true)
          } else {
            setWorkingRaw(raw)
          }
          notify(t('clipboard.loaded', { count }), 'ok')
        } else {
          const created = await createPattern({
            title: `[Clipboard] ${count} objects`.slice(0, 90),
            hit_objects: raw,
            bpm: null,
            cs: Number(settingsRef.current?.default_cs ?? 4) || 4,
            tags: ['clipboard', 'imported'],
            folder: '',
            source_map: '',
            notes: 'Imported from osu! Editor clipboard',
            before_hit_objects: '',
          })
          if (created) notify(t('clipboard.created', { count }), 'ok')
        }
        setClipboardPayload(null)
      } catch (err) {
        notify(t('toast.error_log', { msg: errorText(err) }), 'error')
      } finally {
        setClipboardBusy(false)
      }
    },
    [createPattern, notify, t],
  )

  const clipboardHint = clipboardPayload
    ? clipboardPayload.kind === 'hitobjects'
      ? clipboardPayload.hit_objects || clipboardPayload.text || ''
      : clipboardPayload.text || clipboardPayload.note || ''
    : ''

  const handleNewCreate = async (draft: NewPatternDraft) => {
    setBusy(true)
    try {
      const created = await createPattern({
        title: draft.title,
        hit_objects: draft.hit_objects,
        bpm: draft.bpm,
        cs: draft.cs,
        tags: draft.tags,
        folder: draft.folder,
      })
      if (created) {
        notify(t('toast.created', { title: created.title }), 'ok')
        setDialog(null)
      }
    } finally {
      setBusy(false)
    }
  }

  const handleSave = useCallback(async () => {
    if (!selectedIdRef.current) {
      notify(t('toast.no_pattern'), 'warn')
      return
    }
    const ok = await inspectorRef.current?.save()
    if (ok) setInspectorDirty(false)
  }, [notify, t])

  const handlePatternSaved = useCallback(
    async (updated: Pattern): Promise<boolean> => {
      try {
        const next = patternsRef.current.map((p) => (String(p.id) === String(updated.id) ? updated : p))
        const saved = await callApi<Pattern[]>('save_patterns', { patterns: next })
        setPatterns(saved)
        setSavedAt(nowHHMM())
        return true
      } catch (err) {
        notifyError(err)
        return false
      }
    },
    [notifyError],
  )

  const handleDuplicate = async () => {
    const cur = selected
    if (!cur) return
    setBusy(true)
    try {
      const res = await callApi<{ pattern: Pattern; patterns: Pattern[] }>('duplicate_pattern', {
        id: cur.id,
      })
      setPatterns(res.patterns || [])
      setSelectedId(String(res.pattern.id))
      setWorkingRaw(String(res.pattern.hit_objects || ''))
      setLiveMeta(null)
      setInspectorDirty(false)
      notify(t('toast.duplicated', { title: cur.title }), 'ok')
    } catch (err) {
      notifyError(err)
    } finally {
      setBusy(false)
    }
  }

  const performDeletePattern = useCallback(
    async (id: string) => {
      const target = patternsRef.current.find((p) => String(p.id) === String(id))
      setBusy(true)
      try {
        const res = await callApi<{ patterns: Pattern[]; deleted_id: string }>('delete_pattern', { id })
        setPatterns(res.patterns || [])
        if (String(selectedIdRef.current) === String(id)) {
          const next = (res.patterns || [])[0] ?? null
          setSelectedId(next ? String(next.id) : null)
          setWorkingRaw(next ? String(next.hit_objects || '') : '')
          setLiveMeta(null)
          setInspectorDirty(false)
        }
        notify(t('toast.deleted', { title: target?.title || '' }), 'info')
      } catch (err) {
        notifyError(err)
      } finally {
        setBusy(false)
      }
    },
    [notify, notifyError, t],
  )

  const requestDeletePattern = useCallback(
    (id: string) => {
      const target = patternsRef.current.find((p) => String(p.id) === String(id))
      if (!target) return
      setConfirm({
        title: t('app.delete'),
        message: t('toast.confirm_delete', { title: target.title }),
        confirmLabel: t('app.delete'),
        onConfirm: () => {
          void performDeletePattern(id)
        },
      })
    },
    [performDeletePattern, t],
  )

  /* ----------------------------- Folder actions --------------------------- */
  const handleSelectFolder = useCallback(
    (folder: string) => {
      updateSettings({ active_folder: folder })
    },
    [updateSettings],
  )

  const handleAddFolder = useCallback(() => {
    setPrompt({
      title: t('sidebar.folders'),
      label: t('sidebar.folder_prompt_new'),
      initial: '',
      confirmLabel: t('dialog.ok'),
      onSubmit: (name) => {
        const current = (Array.isArray(settingsRef.current?.folders) ? settingsRef.current?.folders : []) as string[]
        if (current.some((f) => f.toLowerCase() === name.toLowerCase())) {
          notify(t('toast.folder_exists', { name }), 'warn')
          return
        }
        updateSettings({ folders: [...current, name] })
        notify(t('toast.folder_added', { name }), 'ok')
      },
    })
  }, [notify, t, updateSettings])

  const handleRenameFolder = useCallback(() => {
    const active = String(settingsRef.current?.active_folder || ALL_FOLDER)
    if (active === ALL_FOLDER || active === '__uncat__') return
    setPrompt({
      title: t('sidebar.folder_rename'),
      label: t('sidebar.folder_prompt_rename'),
      initial: active,
      confirmLabel: t('dialog.ok'),
      onSubmit: (name) => {
        if (name === active) return
        const current = (Array.isArray(settingsRef.current?.folders) ? settingsRef.current?.folders : []) as string[]
        if (current.some((f) => f.toLowerCase() === name.toLowerCase())) {
          notify(t('toast.folder_exists', { name }), 'warn')
          return
        }
        const nextFolders = current.map((f) => (f === active ? name : f))
        const nextPatterns = patternsRef.current.map((p) => (p.folder === active ? { ...p, folder: name } : p))
        setPatterns(nextPatterns)
        updateSettings({ folders: nextFolders, active_folder: name })
        callApi<Pattern[]>('save_patterns', { patterns: nextPatterns })
          .then((saved) => {
            // Keep any in-memory unsaved raw in sync: patterns list only carries stored fields.
            setPatterns(saved)
          })
          .catch((err) => {
            setPatterns(patternsRef.current)
            notifyError(err)
          })
        notify(t('toast.folder_renamed', { name }), 'ok')
      },
    })
  }, [notify, notifyError, t, updateSettings])

  const handleDeleteFolder = useCallback(() => {
    const active = String(settingsRef.current?.active_folder || ALL_FOLDER)
    if (active === ALL_FOLDER || active === '__uncat__') return
    setConfirm({
      title: t('sidebar.folder_delete'),
      message: t('sidebar.folder_confirm_delete', { name: active }),
      confirmLabel: t('sidebar.folder_delete'),
      onConfirm: () => {
        const current = (Array.isArray(settingsRef.current?.folders) ? settingsRef.current?.folders : []) as string[]
        const nextFolders = current.filter((f) => f !== active)
        const nextPatterns = patternsRef.current.map((p) => (p.folder === active ? { ...p, folder: '' } : p))
        setPatterns(nextPatterns)
        updateSettings({ folders: nextFolders, active_folder: ALL_FOLDER })
        callApi<Pattern[]>('save_patterns', { patterns: nextPatterns })
          .then((saved) => setPatterns(saved))
          .catch((err) => {
            setPatterns(patternsRef.current)
            notifyError(err)
          })
        notify(t('toast.folder_deleted', { name: active }), 'info')
      },
    })
  }, [notify, notifyError, t, updateSettings])

  const handleAssignFolder = useCallback(
    (patternId: string, folder: string) => {
      const next = patternsRef.current.map((p) => (String(p.id) === String(patternId) ? { ...p, folder } : p))
      setPatterns(next)
      callApi<Pattern[]>('save_patterns', { patterns: next })
        .then((saved) => setPatterns(saved))
        .catch((err) => {
          setPatterns(patternsRef.current)
          notifyError(err)
        })
    },
    [notifyError],
  )

  /* --------------------------- Presets / Export / Import ------------------- */
  const handlePresetsLoad = async (ids: string[] | null) => {
    setBusy(true)
    try {
      const res = await callApi<{ patterns: Pattern[]; added: number }>(
        'seed_presets',
        ids ? { ids } : {},
      )
      setPatterns(res.patterns || [])
      if ((res.added || 0) > 0) notify(t('toast.presets_added', { count: res.added }), 'ok')
      else notify(t('toast.presets_none'), 'info')
      setDialog(null)
    } catch (err) {
      notifyError(err)
    } finally {
      setBusy(false)
    }
  }

  const handleExport = async (req: ExportRequest): Promise<boolean> => {
    try {
      let list: Pattern[]
      if (req.scope === 'current') {
        if (!selected) {
          notify(t('toast.no_pattern'), 'warn')
          return false
        }
        list = [{ ...selected, hit_objects: workingRawRef.current }]
      } else if (req.scope === 'all') {
        list = patternsRef.current
      } else {
        list = filteredPatterns
      }
      const extMap: Record<ExportRequest['format'], { ext: string; types: string[] }> = {
        html: { ext: '.html', types: ['HTML (*.html)'] },
        json: { ext: '.json', types: ['JSON (*.json)'] },
        osupack: { ext: '.osupack', types: ['osu Pattern Pack (*.osupack;*.zip)'] },
        txt: { ext: '.txt', types: ['Text HitObjects (*.txt)'] },
      }
      const { ext, types } = extMap[req.format]
      const outPath = await callApi<string>('pick_save_path', {
        default_name: `osu_patterns_export${ext}`,
        file_types: types,
      })
      if (!outPath) return false
      setBusy(true)
      const res = await callApi<{ path: string; count: number }>('export_patterns', {
        format: req.format,
        output_path: outPath,
        patterns: list,
        title: req.title,
      })
      notify(t('toast.exported', { path: res.path || outPath }), 'ok')
      return true
    } catch (err) {
      notifyError(err)
      return false
    } finally {
      setBusy(false)
    }
  }

  const handlePatternsImported = useCallback((next: Pattern[], selectId?: string) => {
    setPatterns(next)
    if (selectId) {
      const picked = next.find((p) => String(p.id) === String(selectId))
      if (picked) {
        setSelectedId(String(picked.id))
        setWorkingRaw(String(picked.hit_objects || ''))
        setLiveMeta(null)
        setInspectorDirty(false)
        return
      }
    }
    if (!selectedIdRef.current || !next.some((p) => String(p.id) === String(selectedIdRef.current))) {
      const first = next[0]
      if (first) {
        setSelectedId(String(first.id))
        setWorkingRaw(String(first.hit_objects || ''))
        setLiveMeta(null)
        setInspectorDirty(false)
      }
    }
  }, [])

  /* ------------------------------ TopBar actions -------------------------- */
  const handleToggleTheme = useCallback(() => {
    const cur = String(settingsRef.current?.appearance_mode || 'Dark').toLowerCase() !== 'light'
    updateSettings({ appearance_mode: cur ? 'Light' : 'Dark' })
  }, [updateSettings])

  const handleToggleLanguage = useCallback(() => {
    const cur = String(settingsRef.current?.language || 'vi').toLowerCase()
    const next = cur === 'vi' ? 'en' : 'vi'
    updateSettings({ language: next })
    notify(next === 'en' ? 'Switched to English' : 'Đã chuyển sang Tiếng Việt', 'info')
  }, [notify, updateSettings])

  const handlePerfChange = useCallback(
    (mode: 'auto' | 'normal' | 'lite') => {
      updateSettings({ performance_mode: mode })
      const label = mode === 'auto' ? t('app.perf_auto') : mode === 'normal' ? t('app.perf_normal') : t('app.perf_lite')
      notify(t('toast.perf_changed', { mode: label }), 'info')
    },
    [notify, t, updateSettings],
  )

  /* ------------------------------ Custom skin ------------------------------ */
  const handleSelectSkin = useCallback(
    (name: string) => {
      const value = String(name || '')
      if (value === String(settingsRef.current?.selected_skin || '')) return
      updateSettings({ selected_skin: value })
    },
    [updateSettings],
  )

  const handleResetSkin = useCallback(() => {
    updateSettings({ selected_skin: '' })
  }, [updateSettings])

  const handlePickSkinsDir = useCallback(async () => {
    setSkinActionBusy(true)
    try {
      const info = normalizeSkinsInfo(await callApi<SkinsInfo>('pick_skins_dir'))
      setSkinsInfo(info)
      if (info.skins_dir) updateSettingsRef.current({ skins_dir: info.skins_dir })
      const current = String(settingsRef.current?.selected_skin || '')
      if (current && !info.skins.some((item) => item.name.toLowerCase() === current.toLowerCase())) {
        updateSettingsRef.current({ selected_skin: '' })
        notifyRef.current(tRef.current('toast.skin_not_found', { name: current }), 'warn')
      }
    } catch (err) {
      notifyRef.current(tRef.current('toast.error_log', { msg: errorText(err) }), 'error')
    } finally {
      setSkinActionBusy(false)
    }
  }, [])

  const handleRescanSkins = useCallback(async () => {
    setSkinActionBusy(true)
    try {
      const info = normalizeSkinsInfo(
        await callApi<SkinsInfo>('rescan_skins', { skins_dir: String(settingsRef.current?.skins_dir || '') }),
      )
      setSkinsInfo(info)
      if (info.skins_dir && info.skins_dir !== String(settingsRef.current?.skins_dir || '')) {
        updateSettingsRef.current({ skins_dir: info.skins_dir })
      }
      const current = String(settingsRef.current?.selected_skin || '')
      if (current && !info.skins.some((item) => item.name.toLowerCase() === current.toLowerCase())) {
        updateSettingsRef.current({ selected_skin: '' })
        notifyRef.current(tRef.current('toast.skin_not_found', { name: current }), 'warn')
      }
    } catch (err) {
      notifyRef.current(tRef.current('toast.error_log', { msg: errorText(err) }), 'error')
    } finally {
      setSkinActionBusy(false)
    }
  }, [])

  /* ---------------------------- Global shortcuts -------------------------- */
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const ctrl = e.ctrlKey || e.metaKey
      if (!ctrl || e.altKey) return
      const key = e.key.toLowerCase()
      if (key === 's') {
        e.preventDefault()
        void handleSave()
      } else if (key === 'n') {
        e.preventDefault()
        setDialog((prev) => prev ?? 'new')
      } else if (key === 'f') {
        e.preventDefault()
        const el = document.getElementById('sidebar-search') as HTMLInputElement | null
        if (el) {
          el.focus()
          el.select()
        }
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [handleSave])

  /* --------------------------------- Render ------------------------------- */
  if (fatal) {
    return (
      <div className="flex h-full items-center justify-center bg-bg p-6 text-center text-sm text-danger">
        {fatal}
      </div>
    )
  }

  if (!ready || !settings) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 bg-bg text-text">
        <div
          className="flex h-10 w-10 items-center justify-center text-sm font-black"
          style={{ backgroundColor: 'var(--accent)', color: 'var(--on-accent)', borderRadius: '999px' }}
        >
          osu
        </div>
        <div className="text-xs text-text-muted">osu! Pattern Manager…</div>
      </div>
    )
  }

  return (
    <I18nContext.Provider value={i18nValue}>
      <div className="flex h-full flex-col overflow-hidden bg-bg text-text" data-app-version={appVersion}>
        <TopBar
          settings={settings}
          isLite={isLite}
          hasSelection={Boolean(selected)}
          dirty={dirty}
          savedAt={savedAt}
          busy={busy}
          onNew={() => setDialog('new')}
          onSave={() => void handleSave()}
          onDuplicate={() => void handleDuplicate()}
          onDelete={() => {
            if (selected) requestDeletePattern(String(selected.id))
          }}
          onPresets={() => setDialog('presets')}
          onImport={() => setDialog('import')}
          onExport={() => setDialog('export')}
          onSettings={() => setSettingsOpen(true)}
          onToggleTheme={handleToggleTheme}
          onToggleLanguage={handleToggleLanguage}
          onPerfChange={handlePerfChange}
        />

        <div className="flex min-h-0 flex-1">
          <Sidebar
            patterns={patterns}
            filtered={filteredPatterns}
            selectedId={selectedId}
            folders={folders}
            activeFolder={activeFolder}
            filters={filters}
            tagOptions={tagOptions}
            filterKey={filterKey}
            onSelectPattern={selectPattern}
            onSelectFolder={handleSelectFolder}
            onAddFolder={handleAddFolder}
            onRenameFolder={handleRenameFolder}
            onDeleteFolder={handleDeleteFolder}
            onAssignFolder={handleAssignFolder}
            onSearchChange={setSearchTerm}
            onFiltersChange={setFilters}
            onClearFilters={() => setFilters(EMPTY_FILTERS)}
          />

          <main className="flex min-w-0 flex-1 flex-col">
            <PatternCanvas
              key={selectedId ?? 'none'}
              ref={canvasRef}
              patternId={selectedId}
              raw={workingRaw}
              beforeRaw={selected?.before_hit_objects || ''}
              bpm={canvasBpm}
              cs={canvasCs}
              isLite={isLite}
              prefs={prefs}
              onPrefsChange={updateSettings}
              onRawChange={handleWorkingRawChange}
              themeKey={themeKey}
              soundEnabled={settings.sound_enabled !== false}
              soundVolume={Number.isFinite(Number(settings.sound_volume)) ? Number(settings.sound_volume) : 0.65}
              onSoundEnabledChange={(enabled) => updateSettings({ sound_enabled: enabled })}
              onSoundVolumeChange={(volume) => updateSettings({ sound_volume: Math.max(0, Math.min(1, volume)) })}
              onNotify={notify}
              skin={activeSkin}
              skinRevision={skinRevision}
              useSkinComboColors={useSkinComboColors}
              selectedSkin={selectedSkinName}
              skins={skinsInfo.skins}
              onSkinChange={handleSelectSkin}
            />
          </main>

          <InspectorPanel
            ref={inspectorRef}
            pattern={selected}
            workingRaw={workingRaw}
            folders={folders}
            canvasRef={canvasRef}
            songsDir={String(settings.songs_dir || '')}
            onSongsDirPersist={(dir) => updateSettings({ songs_dir: dir })}
            onPatternSaved={handlePatternSaved}
            onApplyMeta={handleApplyMeta}
            onCreatePattern={createPattern}
            onDeletePattern={requestDeletePattern}
            onNotify={notify}
            onOpenLightbox={(url) => setLightbox({ url, title: selected?.title })}
            onDirtyChange={setInspectorDirty}
            autoWatch={autoWatch}
            onAutoWatchChange={handleAutoWatchChange}
            clipboardHint={clipboardHint}
            lastExportTimestampMs={settings.last_export_timestamp_ms ?? null}
            lastExportOsuPath={String(settings.last_export_osu_path || '')}
            exportForceNewCombo={settings.export_force_new_combo !== false}
            onUpdateSettings={updateSettings}
            timestampRequest={timestampRequest}
            onRequestConfirm={setConfirm}
          />
        </div>

        {/* ------------------------------- Modals ------------------------------ */}
        <SettingsModal
          open={settingsOpen}
          settings={settings}
          systemInfo={systemInfo}
          isLite={isLite}
          onChange={updateSettings}
          onClose={() => setSettingsOpen(false)}
          activeSkin={activeSkin}
          skinRevision={skinRevision}
          skinsInfo={skinsInfo}
          skinBusy={skinBusy || skinActionBusy}
          onPickSkinsDir={() => void handlePickSkinsDir()}
          onRescanSkins={() => void handleRescanSkins()}
          onResetSkin={handleResetSkin}
        />

        <NewPatternDialog
          open={dialog === 'new'}
          folders={folders}
          defaultFolder={activeFolder !== ALL_FOLDER && activeFolder !== '__uncat__' ? activeFolder : ''}
          defaultCs={Number(settings.default_cs ?? 4) || 4}
          busy={busy}
          onClose={() => setDialog(null)}
          onCreate={(draft) => void handleNewCreate(draft)}
        />

        <PresetsDialog
          open={dialog === 'presets'}
          presets={presets}
          themeKey={themeKey}
          busy={busy}
          onClose={() => setDialog(null)}
          onLoad={(ids) => void handlePresetsLoad(ids)}
        />

        <ExportDialog
          open={dialog === 'export'}
          hasCurrent={Boolean(selected)}
          filteredCount={filteredPatterns.length}
          allCount={patterns.length}
          busy={busy}
          onClose={() => setDialog(null)}
          onExport={handleExport}
        />

        <ImportDialog
          open={dialog === 'import'}
          onClose={() => setDialog(null)}
          onPatternsImported={handlePatternsImported}
          onNotify={notify}
        />

        <PromptDialog state={prompt} onClose={() => setPrompt(null)} />
        <ConfirmDialog state={confirm} onClose={() => setConfirm(null)} />

        <ClipboardBanner
          payload={clipboardPayload}
          busy={clipboardBusy}
          onLoad={(payload) => void handleLoadClipboard(payload)}
          onDismiss={() => setClipboardPayload(null)}
        />

        <Lightbox
          url={lightbox?.url ?? null}
          title={lightbox?.title}
          onClose={() => setLightbox(null)}
        />
      </div>
    </I18nContext.Provider>
  )
}

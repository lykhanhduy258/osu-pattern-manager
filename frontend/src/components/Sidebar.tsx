import { memo, useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import type { Pattern } from '../types'
import { useI18n, type TranslateFn } from '../lib/i18n'
import { classifyPattern } from '../lib/osu'

export const ALL_FOLDER = '__all__'
export const UNCATEGORIZED_FOLDER = '__uncat__'
export const PAGE_SIZE = 50

export interface SidebarFilters {
  tag: string
  type: string
  bpmMin: string
  bpmMax: string
  hasScreenshot: boolean
}

export const EMPTY_FILTERS: SidebarFilters = {
  tag: '',
  type: '',
  bpmMin: '',
  bpmMax: '',
  hasScreenshot: false,
}

export const TYPE_FILTERS = ['circle', 'slider', 'stream', 'jump', 'tech', 'spinner'] as const

/** Classify cache so filtering 100s of patterns on every keystroke stays cheap. */
const typeCache = new Map<string, string[]>()
function getPatternTypes(pattern: Pattern): string[] {
  const key = `${pattern.id}\u0001${pattern.hit_objects || ''}\u0001${(pattern.tags || []).join(',')}\u0001${pattern.bpm ?? ''}`
  const cached = typeCache.get(key)
  if (cached) return cached
  const types = classifyPattern(pattern)
  if (typeCache.size > 2000) typeCache.clear()
  typeCache.set(key, types)
  return types
}

export function matchesFilters(pattern: Pattern, folder: string, search: string, filters: SidebarFilters): boolean {
  const patternFolder = String(pattern.folder || '')
  if (folder === UNCATEGORIZED_FOLDER) {
    if (patternFolder) return false
  } else if (folder && folder !== ALL_FOLDER) {
    if (patternFolder !== folder) return false
  }

  const tags = (pattern.tags || []).map((tg) => String(tg).trim().toLowerCase())
  if (filters.tag && !tags.includes(filters.tag)) return false

  if (filters.type) {
    const types = getPatternTypes(pattern)
    if (!types.includes(filters.type)) return false
  }

  const min = Number.parseFloat(filters.bpmMin)
  const max = Number.parseFloat(filters.bpmMax)
  if (Number.isFinite(min) || Number.isFinite(max)) {
    const bpm = Number(pattern.bpm)
    if (!Number.isFinite(bpm) || bpm <= 0) return false
    if (Number.isFinite(min) && bpm < min) return false
    if (Number.isFinite(max) && bpm > max) return false
  }

  if (filters.hasScreenshot && !pattern.screenshot_filename) return false

  if (search.trim()) {
    const tokens = search.trim().toLowerCase().split(/\s+/)
    const blob = `${pattern.title || ''} ${pattern.folder || ''} ${tags.join(' ')} ${pattern.notes || ''} ${pattern.source_map || ''} ${pattern.bpm ?? ''}`.toLowerCase()
    for (const token of tokens) {
      if (!blob.includes(token)) return false
    }
  }
  return true
}

function dotColorVar(types: string[]): string {
  if (types.includes('spinner')) return 'var(--warn)'
  if (types.includes('stream')) return 'var(--combo-1)'
  if (types.includes('jump')) return 'var(--combo-0)'
  if (types.includes('tech')) return 'var(--combo-2)'
  if (types.includes('slider')) return 'var(--ok)'
  return 'var(--text-dim)'
}

interface PatternCardProps {
  pattern: Pattern
  selected: boolean
  types: string[]
  folders: string[]
  assignLabel: string
  onSelect: (id: string) => void
  onAssignFolder: (id: string, folder: string) => void
}

const PatternCard = memo(function PatternCard({
  pattern,
  selected,
  types,
  folders,
  assignLabel,
  onSelect,
  onAssignFolder,
}: PatternCardProps) {
  const tags = pattern.tags || []
  const visibleTags = tags.slice(0, 4)
  const extraTags = tags.length - visibleTags.length
  const bpm = Number(pattern.bpm)
  const hasBpm = Number.isFinite(bpm) && bpm > 0

  const handleKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      onSelect(pattern.id)
    }
  }

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={() => onSelect(pattern.id)}
      onKeyDown={handleKey}
      aria-pressed={selected}
      className={`group cursor-pointer border p-2 outline-none ${
        selected
          ? 'border-accent bg-accent-soft'
          : 'border-border bg-surface-alt hover:bg-surface-hover'
      }`}
      style={{ borderRadius: 'var(--radius-sm)' }}
    >
      <div className="flex items-start gap-2">
        <span
          className="mt-1 h-2.5 w-2.5 shrink-0 rounded-full"
          style={{ backgroundColor: dotColorVar(types) }}
          aria-hidden
        />
        <div className="min-w-0 flex-1">
          <div className="truncate text-xs font-semibold text-text" title={pattern.title}>
            {pattern.title || '(untitled)'}
          </div>
          <div className="mt-0.5 flex items-center gap-1.5 text-[10px] text-text-muted">
            {hasBpm ? <span className="font-mono">{Math.round(bpm)} BPM</span> : null}
            {pattern.folder ? <span className="truncate">· {pattern.folder}</span> : null}
            {pattern.screenshot_filename ? (
              <span className="ml-auto shrink-0 text-info" title="screenshot">
                ▣
              </span>
            ) : null}
          </div>
        </div>
      </div>

      {visibleTags.length > 0 ? (
        <div className="mt-1.5 flex flex-wrap gap-1 pl-[18px]">
          {visibleTags.map((tg) => (
            <span key={tg} className="chip">
              {tg}
            </span>
          ))}
          {extraTags > 0 ? <span className="chip">+{extraTags}</span> : null}
        </div>
      ) : null}

      <div className="mt-1.5 pl-[18px]" onClick={(e) => e.stopPropagation()}>
        <select
          className="select py-0.5 text-[10px] text-text-muted"
          value={pattern.folder || ''}
          aria-label={assignLabel}
          title={assignLabel}
          onChange={(e) => onAssignFolder(pattern.id, e.target.value)}
        >
          <option value="">—</option>
          {folders.map((f) => (
            <option key={f} value={f}>
              {f}
            </option>
          ))}
        </select>
      </div>
    </div>
  )
})

interface SidebarProps {
  patterns: Pattern[]
  filtered: Pattern[]
  selectedId: string | null
  folders: string[]
  activeFolder: string
  filters: SidebarFilters
  tagOptions: string[]
  filterKey: string
  onSelectPattern: (id: string) => void
  onSelectFolder: (folder: string) => void
  onAddFolder: () => void
  onRenameFolder: () => void
  onDeleteFolder: () => void
  onAssignFolder: (patternId: string, folder: string) => void
  onSearchChange: (query: string) => void
  onFiltersChange: (next: SidebarFilters) => void
  onClearFilters: () => void
}

function SidebarComponent(props: SidebarProps) {
  const { t } = useI18n()
  const { filtered, selectedId, folders, activeFolder, filters, tagOptions, filterKey } = props

  // Debounced search (~120ms) — the input stays instant, filtering waits.
  const [query, setQuery] = useState('')
  const searchChangeRef = useRef(props.onSearchChange)
  searchChangeRef.current = props.onSearchChange
  useEffect(() => {
    const handle = window.setTimeout(() => {
      searchChangeRef.current(query)
    }, 120)
    return () => window.clearTimeout(handle)
  }, [query])

  // Pagination: 50 per page, reset whenever search/filter/folder changes.
  const [limit, setLimit] = useState(PAGE_SIZE)
  useEffect(() => {
    setLimit(PAGE_SIZE)
  }, [filterKey])

  const visible = useMemo(() => filtered.slice(0, limit), [filtered, limit])
  const remaining = Math.max(0, filtered.length - visible.length)
  const loadCount = Math.min(PAGE_SIZE, remaining)

  const folderButtons = useMemo(
    () => [
      { key: ALL_FOLDER, label: t('sidebar.all_patterns') },
      { key: UNCATEGORIZED_FOLDER, label: t('sidebar.uncategorized') },
      ...folders.map((f) => ({ key: f, label: f })),
    ],
    [folders, t],
  )

  const canEditFolder = activeFolder !== ALL_FOLDER && activeFolder !== UNCATEGORIZED_FOLDER

  return (
    <aside className="flex w-[clamp(220px,22vw,300px)] min-w-[220px] shrink-0 flex-col border-r border-border bg-surface">
      <div className="flex items-center justify-between px-3 pt-3">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-text-muted">{t('sidebar.title')}</h2>
        <span className="text-[10px] text-text-dim">
          {t('sidebar.count', { shown: visible.length, total: filtered.length })}
        </span>
      </div>

      <div className="px-3 pt-2">
        <input
          id="sidebar-search"
          type="search"
          className="input"
          placeholder={t('sidebar.search_placeholder')}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          aria-label={t('sidebar.search_placeholder')}
        />
      </div>

      {/* Folders */}
      <div className="mt-3 px-3">
        <div className="mb-1.5 flex items-center justify-between">
          <span className="text-[11px] font-semibold text-text-muted">{t('sidebar.folders')}</span>
          <div className="flex items-center gap-1">
            <button type="button" className="btn btn-ghost px-1.5 py-0.5 text-[11px]" onClick={props.onAddFolder} title={t('sidebar.folder_add')}>
              {t('sidebar.folder_add')}
            </button>
            <button
              type="button"
              className="btn btn-ghost px-1.5 py-0.5 text-[10px]"
              onClick={props.onRenameFolder}
              disabled={!canEditFolder}
              title={t('sidebar.folder_rename')}
            >
              {t('sidebar.folder_rename')}
            </button>
            <button
              type="button"
              className="btn btn-ghost px-1.5 py-0.5 text-[10px] hover:text-danger"
              onClick={props.onDeleteFolder}
              disabled={!canEditFolder}
              title={t('sidebar.folder_delete')}
            >
              {t('sidebar.folder_delete')}
            </button>
          </div>
        </div>
        <div
          className="flex max-h-[132px] flex-wrap gap-1 overflow-y-auto border border-border bg-surface-alt p-1.5"
          style={{ borderRadius: 'var(--radius-sm)' }}
        >
          {folderButtons.map((fb) => (
            <button
              key={fb.key}
              type="button"
              onClick={() => props.onSelectFolder(fb.key)}
              className={`max-w-full truncate border px-2 py-0.5 text-[11px] ${
                activeFolder === fb.key
                  ? 'border-accent bg-accent-soft text-text'
                  : 'border-transparent bg-surface text-text-muted hover:bg-surface-hover hover:text-text'
              }`}
              style={{ borderRadius: 'var(--radius-sm)' }}
              title={fb.label}
            >
              {fb.label}
            </button>
          ))}
        </div>
      </div>

      {/* Filters */}
      <div className="mt-3 px-3">
        <div className="mb-1.5 flex items-center justify-between">
          <span className="text-[11px] font-semibold text-text-muted">{t('sidebar.filters')}</span>
          <button type="button" className="btn btn-ghost px-1.5 py-0.5 text-[10px]" onClick={props.onClearFilters}>
            {t('sidebar.filter_clear')}
          </button>
        </div>
        <div
          className="grid grid-cols-2 gap-x-2 gap-y-1.5 border border-border bg-surface-alt p-2"
          style={{ borderRadius: 'var(--radius-sm)' }}
        >
          <label className="block">
            <span className="mb-0.5 block text-[10px] text-text-muted">{t('sidebar.filter_tag')}</span>
            <select
              className="select py-1 text-[11px]"
              value={filters.tag}
              onChange={(e) => props.onFiltersChange({ ...filters, tag: e.target.value })}
            >
              <option value="">{t('sidebar.filter_all')}</option>
              {tagOptions.map((tg) => (
                <option key={tg} value={tg}>
                  {tg}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="mb-0.5 block text-[10px] text-text-muted">{t('sidebar.filter_type')}</span>
            <select
              className="select py-1 text-[11px]"
              value={filters.type}
              onChange={(e) => props.onFiltersChange({ ...filters, type: e.target.value })}
            >
              <option value="">{t('sidebar.filter_all')}</option>
              {TYPE_FILTERS.map((tp) => (
                <option key={tp} value={tp}>
                  {t(`sidebar.type_${tp}`)}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="mb-0.5 block text-[10px] text-text-muted">{t('sidebar.filter_bpm_min')}</span>
            <input
              type="number"
              className="input py-1 font-mono text-[11px]"
              value={filters.bpmMin}
              min={0}
              onChange={(e) => props.onFiltersChange({ ...filters, bpmMin: e.target.value })}
            />
          </label>
          <label className="block">
            <span className="mb-0.5 block text-[10px] text-text-muted">{t('sidebar.filter_bpm_max')}</span>
            <input
              type="number"
              className="input py-1 font-mono text-[11px]"
              value={filters.bpmMax}
              min={0}
              onChange={(e) => props.onFiltersChange({ ...filters, bpmMax: e.target.value })}
            />
          </label>
          <label className="col-span-2 flex cursor-pointer items-center gap-2 text-[11px] text-text-muted">
            <input
              type="checkbox"
              className="themed-check"
              checked={filters.hasScreenshot}
              onChange={(e) => props.onFiltersChange({ ...filters, hasScreenshot: e.target.checked })}
            />
            {t('sidebar.filter_screenshot')}
          </label>
        </div>
      </div>

      {/* Pattern list */}
      <div className="mt-3 flex min-h-0 flex-1 flex-col">
        <div className="flex-1 space-y-1.5 overflow-y-auto px-3 pb-2">
          {visible.length === 0 ? (
            <div className="px-2 py-6 text-center text-xs text-text-dim">{t('sidebar.empty')}</div>
          ) : (
            visible.map((p) => (
              <PatternCard
                key={p.id}
                pattern={p}
                selected={p.id === selectedId}
                types={getPatternTypes(p)}
                folders={folders}
                assignLabel={t('sidebar.assign_folder')}
                onSelect={props.onSelectPattern}
                onAssignFolder={props.onAssignFolder}
              />
            ))
          )}
          {remaining > 0 ? (
            <button
              type="button"
              className="btn w-full"
              onClick={() => setLimit((n) => n + PAGE_SIZE)}
            >
              {t('sidebar.load_more', { count: loadCount })}
            </button>
          ) : null}
        </div>
      </div>
    </aside>
  )
}

export const Sidebar = memo(SidebarComponent)
export type { TranslateFn }

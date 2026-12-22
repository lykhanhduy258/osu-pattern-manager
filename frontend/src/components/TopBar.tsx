import { memo } from 'react'
import type { Settings } from '../types'
import { useI18n } from '../lib/i18n'

interface TopBarProps {
  settings: Settings
  isLite: boolean
  hasSelection: boolean
  dirty: boolean
  savedAt: string
  busy: boolean
  onNew: () => void
  onSave: () => void
  onDuplicate: () => void
  onDelete: () => void
  onPresets: () => void
  onImport: () => void
  onExport: () => void
  onSettings: () => void
  onToggleTheme: () => void
  onToggleLanguage: () => void
  onPerfChange: (mode: 'auto' | 'normal' | 'lite') => void
}

function TopBarComponent(props: TopBarProps) {
  const { t } = useI18n()
  const { settings, isLite, hasSelection, dirty, savedAt, busy } = props
  const isDark = String(settings.appearance_mode || 'Dark').toLowerCase() !== 'light'
  const lang = String(settings.language || 'vi').toLowerCase()
  const perfMode = String(settings.performance_mode || 'auto').toLowerCase()

  return (
    <header className="flex h-12 shrink-0 items-center gap-2 border-b border-border bg-surface px-3">
      <div className="flex min-w-0 items-center gap-2 pr-2">
        <span
          className="flex h-6 w-6 shrink-0 items-center justify-center text-[11px] font-black"
          style={{ backgroundColor: 'var(--accent)', color: 'var(--on-accent)', borderRadius: '999px' }}
          aria-hidden
        >
          osu
        </span>
        <div className="min-w-0 leading-tight">
          <div className="truncate text-[13px] font-semibold text-text">{t('app.title')}</div>
          <div className="hidden truncate text-[10px] text-text-dim sm:block">{t('app.subtitle')}</div>
        </div>
      </div>

      <div className="mx-1 h-6 w-px shrink-0 bg-border" />

      <nav className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto">
        <button type="button" className="btn btn-primary" onClick={props.onNew} title="Ctrl+N">
          + {t('app.new')}
        </button>
        <button type="button" className="btn btn-soft" onClick={props.onSave} disabled={busy || !hasSelection} title="Ctrl+S">
          {t('app.save')}
        </button>
        <button type="button" className="btn" onClick={props.onDuplicate} disabled={busy || !hasSelection}>
          {t('app.duplicate')}
        </button>
        <button type="button" className="btn btn-danger" onClick={props.onDelete} disabled={busy || !hasSelection}>
          {t('app.delete')}
        </button>
        <div className="mx-1 h-5 w-px shrink-0 bg-border" />
        <button type="button" className="btn" onClick={props.onPresets}>
          {t('app.presets')}
        </button>
        <button type="button" className="btn" onClick={props.onImport}>
          {t('app.import')}
        </button>
        <button type="button" className="btn" onClick={props.onExport}>
          {t('app.export')}
        </button>
      </nav>

      <div className="flex shrink-0 items-center gap-1.5">
        <select
          className="select w-auto py-1 text-[11px]"
          value={perfMode}
          onChange={(e) => props.onPerfChange(e.target.value as 'auto' | 'normal' | 'lite')}
          title={t('app.perf_mode')}
          aria-label={t('app.perf_mode')}
        >
          <option value="auto">{`${t('app.perf_mode')}: ${t('app.perf_auto')}`}</option>
          <option value="normal">{t('app.perf_normal')}</option>
          <option value="lite">{t('app.perf_lite')}</option>
        </select>
        {isLite ? (
          <span className="chip" title="Lite mode active">
            LITE
          </span>
        ) : null}

        <button
          type="button"
          className="btn btn-ghost"
          onClick={props.onToggleLanguage}
          title={t('settings.language')}
        >
          {lang === 'vi' ? 'VI' : 'EN'}
        </button>
        <button
          type="button"
          className="btn btn-ghost"
          onClick={props.onToggleTheme}
          title={isDark ? t('app.theme_light') : t('app.theme_dark')}
        >
          {isDark ? `☀ ${t('app.theme_light')}` : `☾ ${t('app.theme_dark')}`}
        </button>
        <button type="button" className="btn" onClick={props.onSettings}>
          ⚙ {t('app.settings')}
        </button>
        <span
          className="ml-1 hidden max-w-[130px] truncate text-[10px] text-text-dim lg:inline"
          title={dirty ? t('app.unsaved') : savedAt ? t('app.saved_at', { time: savedAt }) : t('app.ready')}
        >
          {dirty ? (
            <span className="text-warn">● {t('app.unsaved')}</span>
          ) : savedAt ? (
            t('app.saved_at', { time: savedAt })
          ) : (
            t('app.ready')
          )}
        </span>
      </div>
    </header>
  )
}

export const TopBar = memo(TopBarComponent)

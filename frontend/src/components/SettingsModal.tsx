import { useEffect, useRef } from 'react'
import type { Settings, SkinsInfo, SystemInfo } from '../types'
import { useI18n } from '../lib/i18n'
import { ACCENT_PRESETS, normalizeHex } from '../lib/theme'
import {
  APP_COMBO_FALLBACK,
  drawSkinHitCircle,
  resolveAppliedComboPalette,
  type ActiveSkin,
} from '../lib/skin'

interface SettingsModalProps {
  open: boolean
  settings: Settings
  systemInfo: SystemInfo
  isLite: boolean
  onChange: (patch: Partial<Settings>) => void
  onClose: () => void
  activeSkin: ActiveSkin | null
  skinRevision: number
  skinsInfo: SkinsInfo
  skinBusy: boolean
  onPickSkinsDir: () => void
  onRescanSkins: () => void
  onResetSkin: () => void
}

const CUSTOM_SWATCHES = ['#22C55E', '#F59E0B', '#FFFFFF', '#A78BFA', '#F97316']
const SCALE_OPTIONS = ['auto', '90%', '100%', '110%', '125%']
const SKIN_PREVIEW_W = 128
const SKIN_PREVIEW_H = 56

export function SettingsModal({
  open,
  settings,
  systemInfo,
  isLite,
  onChange,
  onClose,
  activeSkin,
  skinRevision,
  skinsInfo,
  skinBusy,
  onPickSkinsDir,
  onRescanSkins,
  onResetSkin,
}: SettingsModalProps) {
  const { t } = useI18n()
  const previewRef = useRef<HTMLCanvasElement | null>(null)
  const useSkinComboColors = settings.use_skin_combo_colors !== false

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  // Small live preview: sample hitcircle with skin sprites/tint or app default.
  useEffect(() => {
    if (!open) return
    const canvas = previewRef.current
    if (!canvas) return
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    const width = SKIN_PREVIEW_W
    const height = SKIN_PREVIEW_H
    const pixelW = Math.round(width * dpr)
    const pixelH = Math.round(height * dpr)
    if (canvas.width !== pixelW) canvas.width = pixelW
    if (canvas.height !== pixelH) canvas.height = pixelH
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.setTransform(1, 0, 0, 1, 0, 0)
    ctx.clearRect(0, 0, pixelW, pixelH)
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

    const palette = resolveAppliedComboPalette(activeSkin, useSkinComboColors)
    const color = palette[0] || APP_COMBO_FALLBACK[0]
    const cx = width / 2
    const cy = height / 2
    const radius = 19
    const drewSkin =
      activeSkin != null &&
      drawSkinHitCircle(ctx, activeSkin, cx, cy, radius, color, '12', { allowTint: true })
    if (!drewSkin) {
      ctx.beginPath()
      ctx.arc(cx, cy, radius, 0, Math.PI * 2)
      ctx.fillStyle = color
      ctx.fill()
      ctx.lineWidth = Math.max(1.5, radius * 0.07)
      ctx.strokeStyle = 'rgba(0, 0, 0, 0.45)'
      ctx.stroke()
      ctx.beginPath()
      ctx.arc(cx, cy, radius * 0.74, 0, Math.PI * 2)
      ctx.lineWidth = Math.max(1, radius * 0.1)
      ctx.strokeStyle = 'rgba(255, 255, 255, 0.72)'
      ctx.stroke()
      ctx.fillStyle = '#0F1116'
      ctx.font = `700 ${Math.max(8, Math.round(radius * 0.78))}px 'Segoe UI', sans-serif`
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText('12', cx, cy + 0.5)
    }
    // skinRevision is included so a tint-cache clear/reload redraws the preview.
  }, [open, activeSkin, skinRevision, useSkinComboColors])

  if (!open) return null

  const skinsDir = String(settings.skins_dir || skinsInfo.skins_dir || '')
  const skins = skinsInfo.skins || []
  const selectedSkin = String(settings.selected_skin || '')
  const appliedPalette = resolveAppliedComboPalette(activeSkin, useSkinComboColors)
  const comboIniCount = activeSkin ? activeSkin.data.ini.combo_colors.length : 0

  const isDark = String(settings.appearance_mode || 'Dark').toLowerCase() !== 'light'
  const accent = String(settings.accent || 'pink').toLowerCase()
  const customHex = String(settings.accent_custom_hex || '')
  const customValid = normalizeHex(customHex) !== null
  const perfMode = String(settings.performance_mode || 'auto').toLowerCase()
  const lang = String(settings.language || 'vi').toLowerCase()
  const scaleMode = String(settings.scale_mode || 'auto')
  const smoothEnabled = Boolean(settings.smooth_transitions) && !isLite
  const colorPickerValue = normalizeHex(customHex) || '#FF66AA'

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
        aria-label={t('settings.title')}
        className="panel flex max-h-[90vh] w-[500px] max-w-[94vw] flex-col shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-border px-4 py-3">
          <h2 className="text-sm font-semibold text-text">⚙ {t('settings.title')}</h2>
          <button type="button" className="btn btn-ghost px-2 py-0.5" onClick={onClose} aria-label={t('settings.close')}>
            ✕
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto p-4">
          {/* Appearance */}
          <section>
            <h3 className="section-title">{t('settings.appearance')}</h3>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                className={`btn py-2 ${isDark ? 'btn-active' : ''}`}
                aria-pressed={isDark}
                onClick={() => onChange({ appearance_mode: 'Dark' })}
              >
                ☾ {t('app.theme_dark')}
              </button>
              <button
                type="button"
                className={`btn py-2 ${!isDark ? 'btn-active' : ''}`}
                aria-pressed={!isDark}
                onClick={() => onChange({ appearance_mode: 'Light' })}
              >
                ☀ {t('app.theme_light')}
              </button>
            </div>

            <label className="mt-3 flex cursor-pointer items-start gap-2 text-xs text-text">
              <input
                type="checkbox"
                className="themed-check mt-0.5"
                checked={Boolean(settings.smooth_transitions)}
                onChange={(e) => onChange({ smooth_transitions: e.target.checked })}
              />
              <span>
                <span className="block">{t('settings.smooth_transitions')}</span>
                <span className="block text-[10px] text-text-dim">
                  {smoothEnabled ? t('settings.transitions_on') : t('settings.transitions_off')}
                  {isLite ? ' · LITE' : ''}
                </span>
              </span>
            </label>
          </section>

          {/* Accent */}
          <section>
            <h3 className="section-title">{t('settings.accent')}</h3>
            <div className="grid grid-cols-3 gap-2">
              <button
                type="button"
                className={`btn justify-start py-2 ${accent === 'pink' ? 'btn-active' : ''}`}
                aria-pressed={accent === 'pink'}
                onClick={() => onChange({ accent: 'pink' })}
              >
                <span
                  className="h-3.5 w-3.5 shrink-0 rounded-full border border-border"
                  style={{ backgroundColor: ACCENT_PRESETS.pink }}
                />
                {t('app.accent_pink')}
              </button>
              <button
                type="button"
                className={`btn justify-start py-2 ${accent === 'cyan' ? 'btn-active' : ''}`}
                aria-pressed={accent === 'cyan'}
                onClick={() => onChange({ accent: 'cyan' })}
              >
                <span
                  className="h-3.5 w-3.5 shrink-0 rounded-full border border-border"
                  style={{ backgroundColor: ACCENT_PRESETS.cyan }}
                />
                {t('app.accent_cyan')}
              </button>
              <button
                type="button"
                className={`btn justify-start py-2 ${accent === 'custom' ? 'btn-active' : ''}`}
                aria-pressed={accent === 'custom'}
                onClick={() => onChange({ accent: 'custom' })}
              >
                <span
                  className="h-3.5 w-3.5 shrink-0 rounded-full border border-border"
                  style={{
                    backgroundColor: normalizeHex(customHex) || 'var(--text-dim)',
                  }}
                />
                {t('app.custom_accent')}
              </button>
            </div>

            {accent === 'custom' ? (
              <div className="mt-2 space-y-2 border border-border bg-surface-alt p-2.5" style={{ borderRadius: 'var(--radius-sm)' }}>
                <div className="flex items-center gap-2">
                  <input
                    type="color"
                    className="themed-color h-8 w-10 shrink-0"
                    value={colorPickerValue}
                    onChange={(e) => onChange({ accent_custom_hex: e.target.value.toUpperCase() })}
                    aria-label={t('settings.accent')}
                  />
                  <input
                    type="text"
                    className={`input font-mono ${customHex && !customValid ? '!border-danger' : ''}`}
                    placeholder={t('settings.hex_placeholder')}
                    value={customHex}
                    spellCheck={false}
                    maxLength={7}
                    onChange={(e) => onChange({ accent_custom_hex: e.target.value })}
                    aria-label={t('accent_dialog.hex_label')}
                  />
                </div>
                {customHex && !customValid ? (
                  <div className="text-[10px] text-danger">{t('settings.hex_invalid')}</div>
                ) : null}
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-[10px] text-text-dim">{t('accent_dialog.quick')}:</span>
                  {CUSTOM_SWATCHES.map((hex) => (
                    <button
                      key={hex}
                      type="button"
                      className="h-5 w-5 border border-border"
                      style={{ backgroundColor: hex, borderRadius: '4px' }}
                      onClick={() => onChange({ accent_custom_hex: hex })}
                      title={hex}
                      aria-label={hex}
                    />
                  ))}
                </div>
              </div>
            ) : null}
          </section>

          {/* Performance */}
          <section>
            <h3 className="section-title">{t('settings.performance')}</h3>
            <div className="grid grid-cols-3 gap-2">
              {(['auto', 'normal', 'lite'] as const).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  className={`btn py-2 ${perfMode === mode ? 'btn-active' : ''}`}
                  aria-pressed={perfMode === mode}
                  onClick={() => onChange({ performance_mode: mode })}
                >
                  {mode === 'auto' ? t('app.perf_auto') : mode === 'normal' ? t('app.perf_normal') : t('app.perf_lite')}
                </button>
              ))}
            </div>
            <p className="mt-1.5 text-[10px] leading-relaxed text-text-dim">{t('settings.perf_hint')}</p>
            <div className="mt-1.5 flex items-center justify-between text-[10px] text-text-dim">
              <span>
                {t('settings.system_summary', {
                  cpu: systemInfo.cpu_threads || '?',
                  ram: systemInfo.ram_gb != null ? systemInfo.ram_gb : '?',
                })}
              </span>
              <span className={`chip ${isLite ? '!border-accent !text-text' : ''}`}>{isLite ? 'LITE' : 'NORMAL'}</span>
            </div>
          </section>

          {/* Custom Skin (osu!) */}
          <section>
            <h3 className="section-title">{t('skin.section')}</h3>
            <div
              className="space-y-2.5 border border-border bg-surface-alt p-2.5"
              style={{ borderRadius: 'var(--radius-sm)' }}
            >
              <div className="space-y-0.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="label !mb-0">{t('skin.folder_label')}</span>
                  {skinsInfo.auto_detected ? <span className="chip">{t('skin.auto_detected')}</span> : null}
                </div>
                <div
                  className="break-all font-mono text-[10px] leading-snug text-text-muted"
                  title={skinsDir || undefined}
                >
                  {skinsDir || t('skin.folder_none')}
                </div>
                {!skinsDir ? <div className="text-[10px] text-warn">{t('skin.missing_hint')}</div> : null}
              </div>

              <div className="flex flex-wrap gap-1.5">
                <button
                  type="button"
                  className="btn px-2 py-1 text-[11px]"
                  onClick={onPickSkinsDir}
                  disabled={skinBusy}
                >
                  {t('skin.pick_dir')}
                </button>
                <button
                  type="button"
                  className="btn px-2 py-1 text-[11px]"
                  onClick={onRescanSkins}
                  disabled={skinBusy}
                >
                  {t('skin.rescan')}
                </button>
              </div>

              <div className="flex items-end gap-2">
                <label className="min-w-0 flex-1">
                  <span className="label">{t('skin.select_label')}</span>
                  <select
                    className="select"
                    value={selectedSkin}
                    onChange={(e) => onChange({ selected_skin: e.target.value })}
                    aria-label={t('skin.select_label')}
                  >
                    <option value="">{t('skin.default')}</option>
                    {selectedSkin && !skins.some((item) => item.name === selectedSkin) ? (
                      <option value={selectedSkin}>{selectedSkin}</option>
                    ) : null}
                    {skins.map((item) => (
                      <option key={item.path || item.name} value={item.name}>
                        {item.has_hitcircle ? item.name : `${item.name} (${t('skin.no_hitcircle')})`}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  className="btn px-2 py-1.5 text-[11px]"
                  onClick={onResetSkin}
                  disabled={!selectedSkin && !activeSkin}
                  title={t('skin.reset_default')}
                >
                  {t('skin.reset_default')}
                </button>
              </div>
              {skins.length === 0 && skinsDir ? (
                <div className="text-[10px] text-text-dim">{t('skin.no_skins')}</div>
              ) : null}

              <label className="flex cursor-pointer items-start gap-2 text-xs text-text">
                <input
                  type="checkbox"
                  className="themed-check mt-0.5"
                  checked={useSkinComboColors}
                  onChange={(e) => onChange({ use_skin_combo_colors: e.target.checked })}
                />
                <span>
                  <span className="block">{t('skin.use_combo_colors')}</span>
                  <span className="block text-[10px] text-text-dim">
                    {activeSkin
                      ? t('skin.combo_ini_count', { count: comboIniCount })
                      : t('skin.combo_app_palette')}
                  </span>
                </span>
              </label>

              <div className="space-y-1.5 border-t border-border pt-2">
                <div className="flex items-center justify-between gap-2 text-[10px] text-text-dim">
                  <span>{t('skin.preview')}</span>
                  <span className="flex items-center gap-1">
                    {skinBusy ? <span className="chip">{t('skin.busy')}</span> : null}
                    {activeSkin ? (
                      <>
                        <span className="chip">{activeSkin.data.is_hd_mode ? 'HD' : '1x'}</span>
                        <span className="chip">{isLite ? 'LITE' : 'NORMAL'}</span>
                      </>
                    ) : (
                      <span className="chip">{t('skin.preview_default')}</span>
                    )}
                  </span>
                </div>
                <div className="flex items-center gap-3">
                  <canvas
                    ref={previewRef}
                    className="shrink-0 border border-border bg-bg"
                    style={{
                      width: SKIN_PREVIEW_W,
                      height: SKIN_PREVIEW_H,
                      borderRadius: 'var(--radius-sm)',
                    }}
                    aria-label={t('skin.preview')}
                  />
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="text-[10px] text-text-dim">{t('skin.colors_applied')}</div>
                    <div className="flex flex-wrap gap-1">
                      {appliedPalette.slice(0, 8).map((hex, index) => (
                        <span
                          key={`${hex}-${index}`}
                          className="inline-block h-5 w-5 border border-border"
                          style={{ backgroundColor: hex, borderRadius: '999px' }}
                          title={hex}
                          aria-label={hex}
                        />
                      ))}
                    </div>
                    {activeSkin ? (
                      <div className="truncate text-[10px] text-text-muted" title={activeSkin.data.name}>
                        {t('skin.applied_name', { name: activeSkin.data.name })}
                      </div>
                    ) : null}
                  </div>
                </div>
              </div>
            </div>
          </section>

          {/* Language + scale */}
          <section className="field-row">
            <label className="block">
              <span className="label">{t('settings.language')}</span>
              <select
                className="select"
                value={lang}
                onChange={(e) => onChange({ language: e.target.value })}
              >
                <option value="vi">Tiếng Việt</option>
                <option value="en">English</option>
              </select>
            </label>
            <label className="block">
              <span className="label">{t('settings.scale')}</span>
              <select
                className="select"
                value={SCALE_OPTIONS.includes(scaleMode) ? scaleMode : 'auto'}
                onChange={(e) => onChange({ scale_mode: e.target.value })}
              >
                {SCALE_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {opt === 'auto' ? t('app.scale_auto') : opt}
                  </option>
                ))}
              </select>
            </label>
          </section>
        </div>

        <div className="flex justify-end border-t border-border px-4 py-2.5">
          <button type="button" className="btn btn-primary px-4" onClick={onClose}>
            {t('settings.close')}
          </button>
        </div>
      </div>
    </div>
  )
}

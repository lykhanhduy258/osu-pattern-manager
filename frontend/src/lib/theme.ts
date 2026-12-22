import type { PerformanceMode, ThemeMode } from '../types'

export const DARK_TEXT = '#0F1116'
export const LIGHT_TEXT = '#FFFFFF'
export const DARK_BG = '#0F1116'
export const LIGHT_SURFACE = '#FFFFFF'

export const ACCENT_PRESETS: Record<'pink' | 'cyan', string> = {
  pink: '#FF66AA',
  cyan: '#4DB8FF',
}

export interface AccentPalette {
  primary: string
  hover: string
  soft_dark: string
  soft_light: string
  on_primary: string
}

const HEX_RE = /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/

/** Validate #RGB / #RRGGBB and return canonical uppercase #RRGGBB, or null. */
export function normalizeHex(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const text = value.trim()
  if (!HEX_RE.test(text)) return null
  if (text.length === 4) {
    return ('#' + text[1] + text[1] + text[2] + text[2] + text[3] + text[3]).toUpperCase()
  }
  return text.toUpperCase()
}

export function isHex(value: string): boolean {
  return normalizeHex(value) !== null
}

function hexToRgb(hex: string): [number, number, number] {
  const normalized = normalizeHex(hex)
  if (!normalized) throw new Error(`Invalid HEX color: ${hex}`)
  return [
    parseInt(normalized.slice(1, 3), 16),
    parseInt(normalized.slice(3, 5), 16),
    parseInt(normalized.slice(5, 7), 16),
  ]
}

function rgbToHex(r: number, g: number, b: number): string {
  const clamp = (v: number) => Math.max(0, Math.min(255, Math.round(v)))
  return (
    '#' +
    [clamp(r), clamp(g), clamp(b)]
      .map((v) => v.toString(16).padStart(2, '0'))
      .join('')
      .toUpperCase()
  )
}

export function relativeLuminance(hex: string): number {
  const [r, g, b] = hexToRgb(hex)
  const linear = (channel: number) => {
    const s = channel / 255
    return s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4)
  }
  return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)
}

export function contrastRatio(a: string, b: string): number {
  const la = relativeLuminance(a)
  const lb = relativeLuminance(b)
  const lighter = Math.max(la, lb)
  const darker = Math.min(la, lb)
  return (lighter + 0.05) / (darker + 0.05)
}

export function blendHex(colorA: string, colorB: string, ratioA = 0.5): string {
  const ratio = Math.max(0, Math.min(1, ratioA))
  const [ra, ga, ba] = hexToRgb(colorA)
  const [rb, gb, bb] = hexToRgb(colorB)
  return rgbToHex(ra * ratio + rb * (1 - ratio), ga * ratio + gb * (1 - ratio), ba * ratio + bb * (1 - ratio))
}

/** Pick dark or white text with the higher WCAG contrast against the accent. */
export function chooseOnPrimary(primary: string): string {
  const normalized = normalizeHex(primary)
  if (!normalized) return DARK_TEXT
  return contrastRatio(normalized, DARK_TEXT) >= contrastRatio(normalized, LIGHT_TEXT) ? DARK_TEXT : LIGHT_TEXT
}

/** Slightly darken (or lighten very dark accents) for hover states. */
export function deriveHover(primary: string): string {
  const [r, g, b] = hexToRgb(primary)
  const lum = relativeLuminance(primary)
  if (lum > 0.1) return rgbToHex(r * 0.88, g * 0.88, b * 0.88)
  return rgbToHex(r + (255 - r) * 0.16, g + (255 - g) * 0.16, b + (255 - b) * 0.16)
}

export function buildAccentPalette(primaryHex: string): AccentPalette {
  const primary = normalizeHex(primaryHex)
  if (!primary) throw new Error(`Invalid HEX color: ${primaryHex}`)
  return {
    primary,
    hover: deriveHover(primary),
    soft_dark: blendHex(primary, DARK_BG, 0.2),
    soft_light: blendHex(primary, LIGHT_SURFACE, 0.2),
    on_primary: chooseOnPrimary(primary),
  }
}

export function resolveAccentHex(accent: string, customHex: string): string {
  const name = String(accent || 'pink').toLowerCase()
  if (name === 'cyan') return ACCENT_PRESETS.cyan
  if (name === 'custom') {
    const normalized = normalizeHex(customHex)
    if (normalized) return normalized
  }
  return ACCENT_PRESETS.pink
}

export function resolveIsLite(mode: string, isLowSpec: boolean): boolean {
  const m = String(mode || 'auto').toLowerCase()
  if (m === 'lite') return true
  if (m === 'normal') return false
  return Boolean(isLowSpec)
}

export function normalizePerformanceMode(mode: string): PerformanceMode {
  const m = String(mode || 'auto').toLowerCase()
  return m === 'lite' || m === 'normal' ? m : 'auto'
}

export interface ThemeApplyOptions {
  mode: ThemeMode
  accent: string
  customHex: string
  smoothTransitions: boolean
  lite: boolean
}

/**
 * Apply theme to :root via CSS custom properties only.
 * Never mount/unmount React trees, so Dark/Light & accent swaps never flash.
 */
export function applyTheme(options: ThemeApplyOptions): void {
  const root = document.documentElement
  const mode: ThemeMode = options.mode === 'Light' ? 'Light' : 'Dark'

  root.dataset.theme = mode === 'Light' ? 'light' : 'dark'
  root.dataset.transitions = options.smoothTransitions && !options.lite ? 'on' : 'off'
  root.dataset.perf = options.lite ? 'lite' : 'normal'

  const palette = buildAccentPalette(resolveAccentHex(options.accent, options.customHex))
  const style = root.style
  style.setProperty('--accent', palette.primary)
  style.setProperty('--accent-hover', palette.hover)
  style.setProperty('--accent-soft', mode === 'Light' ? palette.soft_light : palette.soft_dark)
  style.setProperty('--on-accent', palette.on_primary)
}

export function detectAutoScale(): number {
  try {
    const w = window.screen.width
    const h = window.screen.height
    if (w >= 3200 || h >= 1800) return 1.25
    if (w >= 2400 || h >= 1350) return 1.1
    if (w <= 1366 || h <= 768) return 0.9
  } catch {
    // ignore
  }
  return 1.0
}

export function resolveScale(scaleMode: string): number {
  const mode = String(scaleMode || 'auto').trim().toLowerCase()
  if (!mode || mode === 'auto') return detectAutoScale()
  const num = parseFloat(mode.replace('%', ''))
  if (Number.isFinite(num)) {
    const factor = num > 5 ? num / 100 : num
    return Math.max(0.75, Math.min(2.0, factor))
  }
  return detectAutoScale()
}

export function applyScale(scaleMode: string): void {
  const factor = resolveScale(scaleMode)
  document.documentElement.style.fontSize = `${Math.round(16 * factor)}px`
}

/** Read a CSS custom property from :root (used by the canvas renderer). */
export function cssVar(name: string, fallback = '#000000'): string {
  try {
    const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
    return value || fallback
  } catch {
    return fallback
  }
}

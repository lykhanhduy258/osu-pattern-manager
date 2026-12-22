/**
 * In-RAM custom skin state for the canvas.
 *
 * - Exactly one ActiveSkin lives in memory at a time.
 * - Data URLs from the Python backend are decoded asynchronously into
 *   HTMLImageElement objects; switching skins (or returning to default) drops
 *   every old reference and clears the tint cache.
 * - getTintedSprite() renders combo-colored copies of hitcircle / approachcircle
 *   into an offscreen canvas cache. Canvas rendering code only reads the cache so
 *   requestAnimationFrame never performs tint work; prepareTintedSprites() warms
 *   the cache outside the render loop (including Lite mode).
 */
import type { LoadedSkinData, SkinDigitMeta } from '../types'

export const HITCIRCLE_TINT_KEY = 'hitcircle'
export const APPROACHCIRCLE_TINT_KEY = 'approachcircle'
/** osu! 1x reference hitcircle diameter (px). All skin.ini px values use this grid. */
export const OSU_HITCIRCLE_LOGICAL = 128

export const APP_COMBO_FALLBACK = ['#FF66AA', '#66CCFF', '#A78BFA', '#3ECF8E']
const DIGIT_KEYS = ['0', '1', '2', '3', '4', '5', '6', '7', '8', '9']

export type DigitMeta = SkinDigitMeta

export interface ActiveSkin {
  data: LoadedSkinData
  hitcircle: HTMLImageElement | null
  hitcircleoverlay: HTMLImageElement | null
  approachcircle: HTMLImageElement | null
  digits: Record<string, HTMLImageElement | null>
  /** 1x logical sizes from the backend (pre-Lite-downscale), keyed by "0".."9". */
  digitMeta: Record<string, DigitMeta>
}

let activeSkin: ActiveSkin | null = null
let revision = 0
let loadToken = 0
const tintCache = new Map<string, HTMLCanvasElement>()

function bumpRevision(): void {
  revision += 1
}

export function getSkinRevision(): number {
  return revision
}

export function getActiveSkin(): ActiveSkin | null {
  return activeSkin
}

function clearTintCacheInternal(): void {
  tintCache.clear()
}

/** Clear all cached tinted sprites (call on skin/combo-color/HD/Lite changes). */
export function clearTintCache(): void {
  clearTintCacheInternal()
  bumpRevision()
}

function normalizeTintColor(color: string): string {
  const text = String(color || '').trim()
  if (/^#[0-9a-fA-F]{6}$/.test(text)) return text.toUpperCase()
  if (/^#[0-9a-fA-F]{3}$/.test(text)) {
    return ('#' + text[1] + text[1] + text[2] + text[2] + text[3] + text[3]).toUpperCase()
  }
  return text ? text.toUpperCase() : '#FFFFFF'
}

function tintCacheKey(cacheKey: string, color: string): string {
  return `${cacheKey}|${normalizeTintColor(color)}`
}

function decodeSprite(dataUrl: string | null | undefined): Promise<HTMLImageElement | null> {
  if (!dataUrl) return Promise.resolve(null)
  return new Promise<HTMLImageElement | null>((resolve) => {
    const img = new Image()
    img.onload = () => resolve(img)
    img.onerror = () => resolve(null)
    img.src = dataUrl
  })
}

async function buildActiveSkin(data: LoadedSkinData): Promise<ActiveSkin> {
  const assets = data.assets || {
    hitcircle: null,
    hitcircleoverlay: null,
    approachcircle: null,
    digits: {},
  }
  const digitUrls = assets.digits || {}
  const [hitcircle, hitcircleoverlay, approachcircle, ...digitImages] = await Promise.all([
    decodeSprite(assets.hitcircle),
    decodeSprite(assets.hitcircleoverlay),
    decodeSprite(assets.approachcircle),
    ...DIGIT_KEYS.map((digit) => decodeSprite(digitUrls[digit] || null)),
  ])
  const digits: Record<string, HTMLImageElement | null> = {}
  DIGIT_KEYS.forEach((digit, index) => {
    digits[digit] = digitImages[index] || null
  })
  return {
    data,
    hitcircle,
    hitcircleoverlay,
    approachcircle,
    digits,
    digitMeta: sanitizeDigitMeta(data.digit_meta),
  }
}

function sanitizeDigitMeta(raw: LoadedSkinData['digit_meta']): Record<string, DigitMeta> {
  const result: Record<string, DigitMeta> = {}
  if (!raw || typeof raw !== 'object') return result
  const source = raw as Record<string, unknown>
  for (const digit of DIGIT_KEYS) {
    const entry = source[digit]
    if (!entry || typeof entry !== 'object') continue
    const meta = entry as Partial<SkinDigitMeta>
    const logicalW = Number(meta.logical_w)
    const logicalH = Number(meta.logical_h)
    if (!Number.isFinite(logicalW) || logicalW <= 0) continue
    if (!Number.isFinite(logicalH) || logicalH <= 0) continue
    result[digit] = { logical_w: logicalW, logical_h: logicalH, is_2x: meta.is_2x === true }
  }
  return result
}

/**
 * Replace the single in-RAM skin. Passing null returns to the app default.
 * A newer call supersedes older in-flight decodes; stale results are dropped.
 */
export async function setActiveSkinFromLoaded(data: LoadedSkinData | null): Promise<ActiveSkin | null> {
  const token = ++loadToken
  if (!data) {
    activeSkin = null
    clearTintCacheInternal()
    bumpRevision()
    return null
  }
  const built = await buildActiveSkin(data)
  if (token !== loadToken) {
    // Stale decode: release references by not storing them.
    built.hitcircle = null
    built.hitcircleoverlay = null
    built.approachcircle = null
    built.digits = {}
    built.digitMeta = {}
    return activeSkin
  }
  activeSkin = built
  clearTintCacheInternal()
  bumpRevision()
  return activeSkin
}

/**
 * Return a combo-colored offscreen canvas for an image, creating and caching it
 * on first use. Uses source-atop so the sprite's alpha shape is preserved.
 */
export function getTintedSprite(img: HTMLImageElement, colorHex: string, cacheKey: string): HTMLCanvasElement {
  const color = normalizeTintColor(colorHex)
  const key = tintCacheKey(cacheKey, color)
  const cached = tintCache.get(key)
  if (cached) return cached
  const width = Math.max(1, img.naturalWidth || img.width || 1)
  const height = Math.max(1, img.naturalHeight || img.height || 1)
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext('2d')
  if (ctx) {
    ctx.clearRect(0, 0, width, height)
    ctx.drawImage(img, 0, 0, width, height)
    ctx.globalCompositeOperation = 'source-atop'
    ctx.fillStyle = color
    ctx.fillRect(0, 0, width, height)
    ctx.globalCompositeOperation = 'source-over'
  }
  if (tintCache.size > 256) tintCache.clear()
  tintCache.set(key, canvas)
  return canvas
}

/** Cache-only lookup used inside requestAnimationFrame (never creates/tints). */
export function getCachedTintedSprite(
  img: HTMLImageElement,
  colorHex: string,
  cacheKey: string,
): HTMLCanvasElement | null {
  return tintCache.get(tintCacheKey(cacheKey, colorHex)) || null
}

/** Warm the offscreen tint cache for every palette color outside rAF. */
export function prepareTintedSprites(skin: ActiveSkin | null, palette: string[]): void {
  if (!skin) return
  const seen = new Set<string>()
  for (const raw of palette || []) {
    if (typeof raw !== 'string' || !raw.trim()) continue
    const color = normalizeTintColor(raw)
    if (seen.has(color)) continue
    seen.add(color)
    if (skin.hitcircle) getTintedSprite(skin.hitcircle, color, HITCIRCLE_TINT_KEY)
    if (skin.approachcircle) getTintedSprite(skin.approachcircle, color, APPROACHCIRCLE_TINT_KEY)
  }
}

/** App osu! combo palette read from the fixed CSS custom properties. */
export function readAppComboPalette(): string[] {
  if (typeof window === 'undefined' || typeof document === 'undefined') return [...APP_COMBO_FALLBACK]
  try {
    const style = window.getComputedStyle(document.documentElement)
    return [0, 1, 2, 3].map((index) => {
      const value = style.getPropertyValue(`--combo-${index}`).trim()
      return value || APP_COMBO_FALLBACK[index]
    })
  } catch {
    return [...APP_COMBO_FALLBACK]
  }
}

/** skin.ini combo colors when enabled and non-empty, otherwise the app palette. */
export function resolveAppliedComboPalette(skin: ActiveSkin | null, useSkinComboColors: boolean): string[] {
  const iniColors = skin && skin.data && skin.data.ini ? skin.data.ini.combo_colors : []
  if (skin && useSkinComboColors && Array.isArray(iniColors) && iniColors.length > 0) {
    const valid = iniColors.filter(
      (color) => typeof color === 'string' && /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/.test(color.trim()),
    )
    if (valid.length > 0) return valid.map((color) => normalizeTintColor(color))
  }
  return readAppComboPalette()
}

export type DigitImageMap = Record<string, HTMLImageElement | null | undefined>
export type DigitMetaMap = Record<string, SkinDigitMeta | undefined>

export interface ComboDigitPlacement {
  char: string
  img: HTMLImageElement | null
  x: number
  y: number
  width: number
  height: number
}

export interface ComboDigitsLayout {
  /** True only when every digit in the number has a usable sprite + size. */
  complete: boolean
  missingDigits: string[]
  items: ComboDigitPlacement[]
  startX: number
  totalWidth: number
  unitScale: number
  overlapPx: number
}

/**
 * osu!-accurate layout for a combo number made of digit sprites.
 *
 * - All skin.ini values (HitCircleOverlap) live on the 1x logical grid where a
 *   hitcircle is 128 px wide, so the scale to canvas pixels is always
 *   `circleDiameter / 128` regardless of 1x, @2x or Lite-downscaled images.
 * - Each digit is drawn at its logical 1x size scaled by that same factor.
 * - Positive HitCircleOverlap pulls glyphs closer; negative spreads them apart.
 * - `totalWidth` is the exact ink/advance span of the whole cluster and the
 *   cluster is centered on `cx`; `cy` is its vertical center.
 * - Pure function (no DOM access) so it can be unit-tested outside a browser.
 */
export function computeComboDigitsLayout(
  numberStr: string,
  digitImages: DigitImageMap | null | undefined,
  digitMeta: DigitMetaMap | null | undefined,
  hitCircleOverlap: number,
  circleDiameter: number,
  cx = 0,
  cy = 0,
): ComboDigitsLayout {
  const chars = String(numberStr ?? '').split('')
  const diameter =
    Number.isFinite(circleDiameter) && circleDiameter > 0 ? circleDiameter : OSU_HITCIRCLE_LOGICAL
  const unitScale = diameter / OSU_HITCIRCLE_LOGICAL
  const overlapRaw = Number(hitCircleOverlap)
  const overlap = Number.isFinite(overlapRaw) ? overlapRaw : 0
  const overlapPx = overlap * unitScale

  const missingDigits: string[] = []
  const measured = chars.map((ch) => {
    const img = (digitImages && digitImages[ch]) || null
    const meta = digitMeta ? digitMeta[ch] : undefined
    const metaW = meta ? Number(meta.logical_w) : NaN
    const metaH = meta ? Number(meta.logical_h) : NaN
    let logicalW = 0
    let logicalH = 0
    if (Number.isFinite(metaW) && metaW > 0 && Number.isFinite(metaH) && metaH > 0) {
      logicalW = metaW
      logicalH = metaH
    } else if (img) {
      // Legacy payload without digit_meta: approximate the 1x logical size from
      // the decoded image (halve it when the meta still flags an @2x source).
      const divisor = meta && meta.is_2x === true ? 2 : 1
      const naturalW = Math.max(1, img.naturalWidth || img.width || 1)
      const naturalH = Math.max(1, img.naturalHeight || img.height || 1)
      logicalW = naturalW / divisor
      logicalH = naturalH / divisor
    }
    const usable = Boolean(img) && logicalW > 0 && logicalH > 0
    if (!usable) missingDigits.push(ch)
    return {
      char: ch,
      img: usable ? img : null,
      width: usable ? logicalW * unitScale : 0,
      height: usable ? logicalH * unitScale : 0,
    }
  })

  const count = measured.length
  const sumWidth = measured.reduce((sum, item) => sum + item.width, 0)
  const totalWidth = sumWidth - Math.max(0, count - 1) * overlapPx
  const startX = cx - totalWidth / 2
  let cursorX = startX
  const items = measured.map((item) => {
    const placement: ComboDigitPlacement = {
      char: item.char,
      img: item.img,
      x: cursorX,
      y: cy - item.height / 2,
      width: item.width,
      height: item.height,
    }
    cursorX += item.width - overlapPx
    return placement
  })

  return {
    complete: count > 0 && missingDigits.length === 0,
    missingDigits,
    items,
    startX,
    totalWidth,
    unitScale,
    overlapPx,
  }
}

function drawTextNumber(
  ctx: CanvasRenderingContext2D,
  numberText: string,
  cx: number,
  cy: number,
  radius: number,
): void {
  const text = String(numberText ?? '')
  if (!text) return
  const fontSize = Math.max(8, Math.round(radius * 0.78))
  ctx.fillStyle = '#0F1116'
  ctx.font = `700 ${fontSize}px 'Segoe UI', sans-serif`
  ctx.textBaseline = 'middle'
  const chars = Array.from(text)
  if (chars.length === 1) {
    ctx.textAlign = 'center'
    ctx.fillText(text, cx, cy + 0.5)
    return
  }
  // Multi-digit fallback: draw each glyph with slight negative tracking so
  // numbers >= 10 look compact, close to the skin's digit sprites in osu!.
  ctx.textAlign = 'center'
  const tracking = Math.max(0, fontSize * 0.08)
  const widths = chars.map((ch) => ctx.measureText(ch).width)
  const totalWidth = widths.reduce((sum, w) => sum + w, 0) - tracking * (chars.length - 1)
  let cursorX = cx - totalWidth / 2
  chars.forEach((ch, index) => {
    const w = widths[index]
    ctx.fillText(ch, cursorX + w / 2, cy + 0.5)
    cursorX += w - tracking
  })
}

function drawSkinNumber(
  ctx: CanvasRenderingContext2D,
  skin: ActiveSkin,
  numberText: string,
  cx: number,
  cy: number,
  radius: number,
  diameter: number,
): void {
  const overlapRaw = Number(skin.data && skin.data.ini ? skin.data.ini.hitcircle_overlap : 0)
  const overlap = Number.isFinite(overlapRaw) ? overlapRaw : 0
  const layout = computeComboDigitsLayout(
    numberText,
    skin.digits,
    skin.digitMeta,
    overlap,
    diameter,
    cx,
    cy,
  )
  if (!layout.complete) {
    // Any missing digit sprite falls back to app text for this whole note.
    drawTextNumber(ctx, numberText, cx, cy, radius)
    return
  }
  for (const item of layout.items) {
    if (!item.img) continue
    ctx.drawImage(item.img, item.x, item.y, item.width, item.height)
  }
}

export interface SkinDrawOptions {
  /** Allow creating tinted sprites on demand (only outside requestAnimationFrame). */
  allowTint?: boolean
}

/**
 * Draw one hitcircle (circle or slider head) using skin sprites.
 * Returns false when the skin has no hitcircle sprite (or its tint is not ready),
 * so callers can draw the app-default combo circle instead.
 */
export function drawSkinHitCircle(
  ctx: CanvasRenderingContext2D,
  skin: ActiveSkin | null,
  cx: number,
  cy: number,
  rPx: number,
  colorHex: string,
  numberText: string | null,
  options?: SkinDrawOptions,
): boolean {
  if (!skin || !skin.hitcircle) return false
  const allowTint = Boolean(options && options.allowTint)
  const tinted = allowTint
    ? getTintedSprite(skin.hitcircle, colorHex, HITCIRCLE_TINT_KEY)
    : getCachedTintedSprite(skin.hitcircle, colorHex, HITCIRCLE_TINT_KEY)
  if (!tinted) return false

  const radius = Math.max(3, rPx)
  const diameter = radius * 2
  const overlayAbove = skin.data.ini.hitcircle_overlay_above_number !== false

  ctx.save()
  ctx.drawImage(tinted, cx - radius, cy - radius, diameter, diameter)

  const overlay = skin.hitcircleoverlay
  const drawOverlay = () => {
    if (!overlay) return
    ctx.drawImage(overlay, cx - radius, cy - radius, diameter, diameter)
  }
  const drawNumber = () => {
    if (!numberText) return
    // Shared by PatternCanvas circles, slider heads and the Settings preview.
    drawSkinNumber(ctx, skin, numberText, cx, cy, radius, diameter)
  }

  if (overlayAbove) {
    // tinted hitcircle -> combo number -> original hitcircleoverlay
    drawNumber()
    drawOverlay()
  } else {
    // tinted hitcircle -> original hitcircleoverlay -> combo number
    drawOverlay()
    drawNumber()
  }
  ctx.restore()
  return true
}

/**
 * Draw a tinted approachcircle from the pre-warmed cache.
 * Returns false when the skin has no approachcircle sprite / tint not ready.
 */
export function drawSkinApproachCircle(
  ctx: CanvasRenderingContext2D,
  skin: ActiveSkin | null,
  cx: number,
  cy: number,
  colorHex: string,
  ringRadiusPx: number,
): boolean {
  if (!skin || !skin.approachcircle) return false
  const tinted = getCachedTintedSprite(skin.approachcircle, colorHex, APPROACHCIRCLE_TINT_KEY)
  if (!tinted) return false
  const size = Math.max(2, ringRadiusPx * 2)
  ctx.drawImage(tinted, cx - size / 2, cy - size / 2, size, size)
  return true
}

/**
 * Pure canvas-2D drawing helpers for PatternCanvas.
 *
 * Static scene (playfield, grid, ghost, objects, numbers, flow, spacing) is drawn
 * here into an offscreen layer and only rebuilt when data / view / cs / toggles /
 * theme / size change. Playback overlays stay in PatternCanvas.tsx.
 */
import type { HitObject, SliderData } from '../types'
import { cssVar } from './theme'
import { drawSkinHitCircle, type ActiveSkin } from './skin'
import {
  PLAYFIELD_H,
  PLAYFIELD_W,
  clamp,
  csToDrawRadius,
  endTime,
  parseHitObjects,
  parseSlider,
  sampleSliderCurve,
  updateSliderAnchors,
} from './osu'

export interface ViewState {
  zoom: number
  panX: number
  panY: number
}

export interface CanvasColors {
  canvasBg: string
  playfieldBg: string
  gridLine: string
  gridCenter: string
  text: string
  textMuted: string
  textDim: string
  warn: string
  danger: string
  accent: string
  onAccent: string
  combo: string[]
}

export const OSU_COMBO_FALLBACK = ['#FF66AA', '#66CCFF', '#A78BFA', '#3ECF8E']
export const LITE_PLAYBACK_INTERVAL = 31 // ms → ~32 FPS cap in lite mode
export const MAX_NORMAL_DPR = 2
const TAU = Math.PI * 2

export function readCanvasColors(): CanvasColors {
  return {
    canvasBg: cssVar('--canvas-bg', '#0B0D12'),
    playfieldBg: cssVar('--playfield-bg', '#121620'),
    gridLine: cssVar('--grid-line', '#1E2434'),
    gridCenter: cssVar('--grid-center', '#2F3952'),
    text: cssVar('--text', '#EAEEF6'),
    textMuted: cssVar('--text-muted', '#929BB0'),
    textDim: cssVar('--text-dim', '#6B7489'),
    warn: cssVar('--warn', '#F5A623'),
    danger: cssVar('--danger', '#F0566A'),
    accent: cssVar('--accent', '#FF66AA'),
    onAccent: cssVar('--on-accent', '#0F1116'),
    combo: [0, 1, 2, 3].map((i) => cssVar(`--combo-${i}`, OSU_COMBO_FALLBACK[i])),
  }
}

export function hexToRgba(hex: string, alpha: number): string {
  const normalized = normalizeLooseHex(hex)
  if (!normalized) return hex
  const r = parseInt(normalized.slice(1, 3), 16)
  const g = parseInt(normalized.slice(3, 5), 16)
  const b = parseInt(normalized.slice(5, 7), 16)
  return `rgba(${r}, ${g}, ${b}, ${clamp(alpha, 0, 1)})`
}

function normalizeLooseHex(value: string): string | null {
  const text = String(value || '').trim()
  if (/^#[0-9a-fA-F]{6}$/.test(text)) return text.toUpperCase()
  if (/^#[0-9a-fA-F]{3}$/.test(text)) {
    return ('#' + text[1] + text[1] + text[2] + text[2] + text[3] + text[3]).toUpperCase()
  }
  return null
}

/* ----------------------------- View transform ----------------------------- */

export function fitScale(width: number, height: number): number {
  return Math.min(width / PLAYFIELD_W, height / PLAYFIELD_H)
}

export function viewScale(view: ViewState, width: number, height: number): number {
  return fitScale(width, height) * view.zoom
}

export function toScreen(
  view: ViewState,
  width: number,
  height: number,
  wx: number,
  wy: number,
): [number, number] {
  const s = viewScale(view, width, height)
  return [
    width / 2 + (wx - PLAYFIELD_W / 2 + view.panX) * s,
    height / 2 + (wy - PLAYFIELD_H / 2 + view.panY) * s,
  ]
}

export function toWorld(
  view: ViewState,
  width: number,
  height: number,
  sx: number,
  sy: number,
): [number, number] {
  const s = viewScale(view, width, height) || 1
  return [
    (sx - width / 2) / s + PLAYFIELD_W / 2 - view.panX,
    (sy - height / 2) / s + PLAYFIELD_H / 2 - view.panY,
  ]
}

/* ----------------------------- Geometry helpers --------------------------- */

export function distToSegment(
  px: number,
  py: number,
  ax: number,
  ay: number,
  bx: number,
  by: number,
): number {
  const dx = bx - ax
  const dy = by - ay
  const len2 = dx * dx + dy * dy
  if (len2 < 1e-9) return Math.hypot(px - ax, py - ay)
  const t = clamp(((px - ax) * dx + (py - ay) * dy) / len2, 0, 1)
  return Math.hypot(px - (ax + dx * t), py - (ay + dy * t))
}

const curveCache = new Map<string, [number, number][]>()
export function clearCurveCache(): void {
  curveCache.clear()
}

export function sliderPoints(obj: HitObject): [number, number][] {
  if (obj.kind !== 'slider') return []
  const cached = curveCache.get(obj.raw)
  if (cached) return cached
  const slider = parseSlider(obj)
  const pts = slider ? sampleSliderCurve(slider) : []
  if (curveCache.size > 2500) curveCache.clear()
  curveCache.set(obj.raw, pts)
  return pts
}

export function cloneObject(obj: HitObject): HitObject {
  return { ...obj, rest: [...obj.rest] }
}

export function snapValue(value: number, span: number, snapDiv: number): number {
  if (snapDiv <= 0) return Math.round(value)
  const step = span / snapDiv
  return Math.round(Math.round(value) / step) * step
}

/** Translate an object (slider head + control points) by dx/dy, clamped to the playfield. */
export function translateObject(obj: HitObject, dx: number, dy: number): HitObject {
  if (obj.kind === 'slider') {
    const slider = parseSlider(obj)
    if (slider) {
      const anchors = slider.anchors.map(
        ([ax, ay]) =>
          [
            clamp(Math.round(ax + dx), 0, PLAYFIELD_W),
            clamp(Math.round(ay + dy), 0, PLAYFIELD_H),
          ] as [number, number],
      )
      return updateSliderAnchors(cloneObject(obj), anchors)
    }
  }
  const next = cloneObject(obj)
  next.x = clamp(Math.round(obj.x + dx), 0, PLAYFIELD_W)
  next.y = clamp(Math.round(obj.y + dy), 0, PLAYFIELD_H)
  next.raw = `${next.x},${next.y},${next.time},${next.obj_type},${next.hit_sound}${
    next.rest.length ? ',' + next.rest.join(',') : ''
  }`
  return next
}

export function translateAnchor(
  obj: HitObject,
  anchorIdx: number,
  anchor: [number, number],
): HitObject {
  const slider = parseSlider(obj)
  if (!slider || anchorIdx <= 0 || anchorIdx >= slider.anchors.length) return obj
  const anchors = slider.anchors.map((a) => [a[0], a[1]] as [number, number])
  anchors[anchorIdx] = [Math.round(anchor[0]), Math.round(anchor[1])]
  const updated = updateSliderAnchors(cloneObject(obj), anchors)
  updated.x = Math.round(anchor[0])
  updated.y = Math.round(anchor[1])
  return updated
}

export function hitTestObject(obj: HitObject, wx: number, wy: number, radius: number): boolean {
  if (obj.kind === 'spinner') {
    return Math.hypot(wx - PLAYFIELD_W / 2, wy - PLAYFIELD_H / 2) <= 175
  }
  if (Math.hypot(wx - obj.x, wy - obj.y) <= radius * 1.08) return true
  if (obj.kind === 'slider') {
    const pts = sliderPoints(obj)
    for (let i = 1; i < pts.length; i += 1) {
      if (
        distToSegment(wx, wy, pts[i - 1][0], pts[i - 1][1], pts[i][0], pts[i][1]) <=
        radius * 0.95
      ) {
        return true
      }
    }
    const end = pts[pts.length - 1]
    if (end && Math.hypot(wx - end[0], wy - end[1]) <= radius * 0.9) return true
  }
  return false
}

/** Combo color per object following osu!'s new-combo rules (fixed palette). */
export function computeComboColors(objects: HitObject[], palette: string[]): string[] {
  const out: string[] = []
  let combo = 0
  for (let i = 0; i < objects.length; i += 1) {
    const obj = objects[i]
    if (i === 0) combo = 0
    else if (obj.is_new_combo) combo = (combo + 1) % palette.length
    out.push(palette[combo] ?? palette[0])
  }
  return out
}

/* ----------------------------- Static scene ------------------------------- */

export interface StaticSceneParams {
  width: number
  height: number
  dpr: number
  view: ViewState
  cs: number
  bpm: number | null
  showGrid: boolean
  showFlow: boolean
  showNumbers: boolean
  showSpacing: boolean
  showGhost: boolean
  ghostRaw: string
  objects: HitObject[]
  colors: CanvasColors
  previewActive: boolean
  lite: boolean
  /** Applied combo palette (skin.ini colors when enabled, else app osu! palette). */
  palette?: string[]
  /** Active custom skin, or null/undefined for the app default look. */
  skin?: ActiveSkin | null
}

function drawComboCircle(
  ctx: CanvasRenderingContext2D,
  p: StaticSceneParams,
  cx: number,
  cy: number,
  rPx: number,
  color: string,
  numberText: string | null,
): void {
  // Custom skin first (cache-only tint lookup: never tints inside rAF).
  if (p.skin && drawSkinHitCircle(ctx, p.skin, cx, cy, rPx, color, numberText)) {
    return
  }
  const radius = Math.max(3, rPx)
  ctx.beginPath()
  ctx.arc(cx, cy, radius, 0, TAU)
  ctx.fillStyle = color
  ctx.fill()
  ctx.lineWidth = Math.max(1.5, radius * 0.07)
  ctx.strokeStyle = 'rgba(0, 0, 0, 0.45)'
  ctx.stroke()
  ctx.beginPath()
  ctx.arc(cx, cy, radius * 0.74, 0, TAU)
  ctx.lineWidth = Math.max(1, radius * 0.1)
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.72)'
  ctx.stroke()
  if (numberText) {
    ctx.fillStyle = '#0F1116'
    ctx.font = `700 ${Math.max(8, Math.round(radius * 0.78))}px 'Segoe UI', sans-serif`
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.fillText(numberText, cx, cy + 0.5)
  }
}

function drawSliderShape(
  ctx: CanvasRenderingContext2D,
  p: StaticSceneParams,
  obj: HitObject,
  color: string,
  S: (x: number, y: number) => [number, number],
  s: number,
  numberText: string | null,
): void {
  const rWorld = csToDrawRadius(p.cs)
  const rPx = Math.max(4, rWorld * s)
  const slider: SliderData | null = parseSlider(obj)
  const points = sliderPoints(obj)
  if (!slider || points.length < 2) {
    const [hx, hy] = S(obj.x, obj.y)
    drawComboCircle(ctx, p, hx, hy, rPx, color, numberText)
    return
  }
  const screenPts = points.map(([x, y]) => S(x, y))
  const trace = () => {
    ctx.beginPath()
    ctx.moveTo(screenPts[0][0], screenPts[0][1])
    for (let i = 1; i < screenPts.length; i += 1) {
      ctx.lineTo(screenPts[i][0], screenPts[i][1])
    }
  }
  ctx.save()
  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'
  // Combo-colored outer body
  trace()
  ctx.globalAlpha = 0.94
  ctx.strokeStyle = color
  ctx.lineWidth = Math.max(3, rPx * 2)
  ctx.stroke()
  // Hollow inner body using the playfield color
  trace()
  ctx.globalAlpha = 0.84
  ctx.strokeStyle = p.colors.playfieldBg
  ctx.lineWidth = Math.max(1.5, rPx * 2 * 0.6)
  ctx.stroke()
  // Center guide
  trace()
  ctx.globalAlpha = 0.7
  ctx.strokeStyle = color
  ctx.lineWidth = Math.max(1, rPx * 0.16)
  ctx.stroke()
  ctx.globalAlpha = 1

  // End cap
  const end = screenPts[screenPts.length - 1]
  ctx.beginPath()
  ctx.arc(end[0], end[1], Math.max(2.5, rPx * 0.4), 0, TAU)
  ctx.fillStyle = color
  ctx.fill()

  // Repeat markers
  if (slider.slides > 1 && screenPts.length > 3) {
    for (let k = 1; k < slider.slides; k += 1) {
      const mid = screenPts[Math.min(screenPts.length - 1, Math.floor((screenPts.length * k) / slider.slides))]
      ctx.beginPath()
      ctx.arc(mid[0], mid[1], Math.max(3, rPx * 0.52), 0, TAU)
      ctx.fillStyle = p.colors.playfieldBg
      ctx.fill()
      ctx.lineWidth = Math.max(1.5, rPx * 0.18)
      ctx.strokeStyle = color
      ctx.stroke()
    }
  }
  ctx.restore()

  // Head circle (drawn last so the number stays readable)
  const [hx, hy] = S(obj.x, obj.y)
  drawComboCircle(ctx, p, hx, hy, rPx, color, numberText)
}

function drawGhostObjects(
  ctx: CanvasRenderingContext2D,
  p: StaticSceneParams,
  S: (x: number, y: number) => [number, number],
  s: number,
): void {
  if (!p.showGhost || !p.ghostRaw || !p.ghostRaw.trim()) return
  const { objects } = parseHitObjects(p.ghostRaw)
  if (!objects.length) return
  const rPx = Math.max(4, csToDrawRadius(p.cs) * s)
  ctx.save()
  ctx.globalAlpha = 0.42
  ctx.strokeStyle = p.colors.textDim
  ctx.fillStyle = p.colors.textDim
  ctx.lineWidth = Math.max(1.5, rPx * 0.14)
  ctx.setLineDash([5, 4])
  for (const obj of objects) {
    if (obj.kind === 'circle') {
      const [cx, cy] = S(obj.x, obj.y)
      ctx.beginPath()
      ctx.arc(cx, cy, rPx, 0, TAU)
      ctx.stroke()
    } else if (obj.kind === 'slider') {
      const pts = sliderPoints(obj).map(([x, y]) => S(x, y))
      if (pts.length >= 2) {
        ctx.beginPath()
        ctx.moveTo(pts[0][0], pts[0][1])
        for (let i = 1; i < pts.length; i += 1) ctx.lineTo(pts[i][0], pts[i][1])
        ctx.lineWidth = Math.max(2, rPx * 1.5)
        ctx.stroke()
        ctx.lineWidth = Math.max(1.5, rPx * 0.14)
      }
    } else {
      const [cx, cy] = S(PLAYFIELD_W / 2, PLAYFIELD_H / 2)
      ctx.beginPath()
      ctx.arc(cx, cy, 150 * s, 0, TAU)
      ctx.stroke()
    }
  }
  ctx.restore()
}

export function drawStaticScene(ctx: CanvasRenderingContext2D, p: StaticSceneParams): void {
  const { width, height, dpr, view, colors } = p
  ctx.setTransform(1, 0, 0, 1, 0, 0)
  ctx.clearRect(0, 0, Math.max(1, Math.round(width * dpr)), Math.max(1, Math.round(height * dpr)))
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.fillStyle = colors.canvasBg
  ctx.fillRect(0, 0, width, height)

  const s = viewScale(view, width, height)
  const S = (x: number, y: number): [number, number] => toScreen(view, width, height, x, y)
  const [px0, py0] = S(0, 0)
  const [px1, py1] = S(PLAYFIELD_W, PLAYFIELD_H)

  ctx.save()
  ctx.beginPath()
  ctx.rect(px0, py0, px1 - px0, py1 - py0)
  ctx.clip()
  ctx.fillStyle = colors.playfieldBg
  ctx.fillRect(px0, py0, px1 - px0, py1 - py0)

  // Grid
  if (p.showGrid) {
    const step = p.lite ? 64 : 32
    ctx.lineWidth = 1
    ctx.strokeStyle = colors.gridLine
    ctx.beginPath()
    for (let x = step; x < PLAYFIELD_W; x += step) {
      if (x === PLAYFIELD_W / 2) continue
      const [sx] = S(x, 0)
      ctx.moveTo(Math.round(sx) + 0.5, py0)
      ctx.lineTo(Math.round(sx) + 0.5, py1)
    }
    for (let y = step; y < PLAYFIELD_H; y += step) {
      if (y === PLAYFIELD_H / 2) continue
      const [, sy] = S(0, y)
      ctx.moveTo(px0, Math.round(sy) + 0.5)
      ctx.lineTo(px1, Math.round(sy) + 0.5)
    }
    ctx.stroke()
    ctx.strokeStyle = colors.gridCenter
    ctx.beginPath()
    const [cx] = S(PLAYFIELD_W / 2, 0)
    const [, cy] = S(0, PLAYFIELD_H / 2)
    ctx.moveTo(Math.round(cx) + 0.5, py0)
    ctx.lineTo(Math.round(cx) + 0.5, py1)
    ctx.moveTo(px0, Math.round(cy) + 0.5)
    ctx.lineTo(px1, Math.round(cy) + 0.5)
    ctx.stroke()
  }

  // Ghost before-pattern
  drawGhostObjects(ctx, p, S, s)

  // Objects (preview replaces the visual object list while active)
  const palette = p.palette && p.palette.length > 0 ? p.palette : colors.combo
  const comboColors = computeComboColors(p.objects, palette)
  const rPx = Math.max(4, csToDrawRadius(p.cs) * s)
  for (let i = 0; i < p.objects.length; i += 1) {
    const obj = p.objects[i]
    const color = comboColors[i]
    const numberText = p.showNumbers ? String(i + 1) : null
    if (obj.kind === 'circle') {
      const [cx, cy] = S(obj.x, obj.y)
      drawComboCircle(ctx, p, cx, cy, rPx, color, numberText)
    } else if (obj.kind === 'slider') {
      drawSliderShape(ctx, p, obj, color, S, s, numberText)
    } else {
      const [cx, cy] = S(PLAYFIELD_W / 2, PLAYFIELD_H / 2)
      ctx.save()
      ctx.beginPath()
      ctx.arc(cx, cy, 158 * s, 0, TAU)
      ctx.setLineDash([10, 7])
      ctx.lineWidth = Math.max(2, 3 * s)
      ctx.strokeStyle = color
      ctx.stroke()
      ctx.setLineDash([])
      ctx.fillStyle = hexToRgba(color, 0.12)
      ctx.fill()
      const durationSec = Math.max(0, (endTime(obj, p.bpm) - obj.time) / 1000)
      ctx.fillStyle = colors.text
      ctx.globalAlpha = 0.86
      ctx.font = `700 ${Math.max(10, Math.round(12 * s))}px 'Segoe UI', sans-serif`
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText(`SPINNER ${durationSec.toFixed(1)}s`, cx, cy)
      ctx.restore()
    }
  }

  // Flow arrows
  if (p.showFlow && p.objects.length >= 2) {
    ctx.save()
    ctx.strokeStyle = colors.textDim
    ctx.fillStyle = colors.textDim
    ctx.globalAlpha = 0.72
    ctx.lineWidth = Math.max(1, 1.5 * Math.min(2, s))
    ctx.lineCap = 'round'
    for (let i = 0; i < p.objects.length - 1; i += 1) {
      const a = p.objects[i]
      const b = p.objects[i + 1]
      if (a.kind === 'spinner' || b.kind === 'spinner') continue
      const [ax, ay] = S(a.x, a.y)
      const [bx, by] = S(b.x, b.y)
      if (Math.hypot(bx - ax, by - ay) < 4) continue
      ctx.beginPath()
      ctx.moveTo(ax, ay)
      ctx.lineTo(bx, by)
      ctx.stroke()
      const angle = Math.atan2(by - ay, bx - ax)
      const mx = ax + (bx - ax) * 0.58
      const my = ay + (by - ay) * 0.58
      const headLen = Math.max(6, 8 * Math.min(1.6, s))
      ctx.beginPath()
      ctx.moveTo(mx, my)
      ctx.lineTo(mx - Math.cos(angle - 0.45) * headLen, my - Math.sin(angle - 0.45) * headLen)
      ctx.lineTo(mx - Math.cos(angle + 0.45) * headLen, my - Math.sin(angle + 0.45) * headLen)
      ctx.closePath()
      ctx.fill()
    }
    ctx.restore()
  }

  // Spacing lines + distance labels
  if (p.showSpacing && p.objects.length >= 2) {
    ctx.save()
    ctx.strokeStyle = colors.warn
    ctx.fillStyle = colors.warn
    ctx.globalAlpha = 0.85
    ctx.lineWidth = 1
    ctx.font = `600 ${Math.max(9, Math.round(10 * Math.min(1.25, s)))}px Consolas, monospace`
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    const pairCount = Math.min(p.objects.length - 1, 400)
    for (let i = 0; i < pairCount; i += 1) {
      const a = p.objects[i]
      const b = p.objects[i + 1]
      if (a.kind === 'spinner' || b.kind === 'spinner') continue
      const [ax, ay] = S(a.x, a.y)
      const [bx, by] = S(b.x, b.y)
      ctx.beginPath()
      ctx.moveTo(ax, ay)
      ctx.lineTo(bx, by)
      ctx.stroke()
      const dist = Math.round(Math.hypot(b.x - a.x, b.y - a.y))
      const mx = (ax + bx) / 2
      const my = (ay + by) / 2
      const nx = -(by - ay)
      const ny = bx - ax
      const len = Math.hypot(nx, ny) || 1
      const ox = mx + (nx / len) * 10
      const oy = my + (ny / len) * 10
      ctx.lineWidth = 3
      ctx.strokeStyle = hexToRgba(colors.playfieldBg, 0.85)
      ctx.strokeText(String(dist), ox, oy)
      ctx.fillStyle = colors.warn
      ctx.fillText(String(dist), ox, oy)
      ctx.lineWidth = 1
      ctx.strokeStyle = colors.warn
    }
    ctx.restore()
  }

  ctx.restore()

  // Playfield frame
  ctx.strokeStyle = colors.gridCenter
  ctx.lineWidth = 1.5
  ctx.strokeRect(px0 + 0.75, py0 + 0.75, px1 - px0 - 1.5, py1 - py0 - 1.5)

  // Transform-preview accent frame
  if (p.previewActive) {
    ctx.save()
    ctx.fillStyle = hexToRgba(colors.accent, 0.06)
    ctx.fillRect(px0, py0, px1 - px0, py1 - py0)
    ctx.strokeStyle = colors.accent
    ctx.lineWidth = 2
    ctx.setLineDash([7, 5])
    ctx.strokeRect(px0 + 2, py0 + 2, px1 - px0 - 4, py1 - py0 - 4)
    ctx.restore()
  }
}

export function renderStaticToCanvas(canvas: HTMLCanvasElement, params: StaticSceneParams): void {
  const w = Math.max(1, Math.round(params.width * params.dpr))
  const h = Math.max(1, Math.round(params.height * params.dpr))
  if (canvas.width !== w) canvas.width = w
  if (canvas.height !== h) canvas.height = h
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  drawStaticScene(ctx, params)
}

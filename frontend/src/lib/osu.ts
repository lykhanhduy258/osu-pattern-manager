import type { HitObject, PairMetrics, Pattern, SliderData } from '../types'

export const PLAYFIELD_W = 512
export const PLAYFIELD_H = 384

export const TYPE_CIRCLE = 1
export const TYPE_SLIDER = 2
export const TYPE_NEW_COMBO = 4
export const TYPE_SPINNER = 8

export function clamp(val: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, val))
}

/** osu!standard circle radius in 512x384 playfield units. */
export function csToRadius(cs = 4): number {
  const csVal = clamp(Number(cs) || 0, 0, 10)
  return Math.max(8, 54.4 - 4.48 * csVal)
}

export function csToDrawRadius(cs = 4): number {
  return Math.max(10, Math.min(38, csToRadius(cs) * 0.62))
}

export function kindOf(objType: number): HitObject['kind'] {
  if (objType & TYPE_SLIDER) return 'slider'
  if (objType & TYPE_SPINNER) return 'spinner'
  return 'circle'
}

function makeObject(
  raw: string,
  x: number,
  y: number,
  time: number,
  objType: number,
  hitSound: number,
  rest: string[],
): HitObject {
  return {
    raw,
    x,
    y,
    time,
    obj_type: objType,
    hit_sound: hitSound,
    rest,
    kind: kindOf(objType),
    is_new_combo: Boolean(objType & TYPE_NEW_COMBO),
  }
}

export function parseHitObjects(rawText: string): { objects: HitObject[]; errors: string[] } {
  const objects: HitObject[] = []
  const errors: string[] = []
  if (!rawText || !rawText.trim()) return { objects, errors: ['No [HitObjects] text provided.'] }

  const lines = rawText.split(/\r?\n/)
  const hasSectionHeader = lines.some((l) => l.trim().toLowerCase() === '[hitobjects]')
  let inSection = false

  lines.forEach((line, index) => {
    const stripped = line.trim()
    if (!stripped || stripped.startsWith('//')) return
    if (stripped.startsWith('[') && stripped.endsWith(']')) {
      inSection = stripped.toLowerCase() === '[hitobjects]'
      return
    }
    if (hasSectionHeader && !inSection) return

    const parts = stripped.split(',').map((p) => p.trim())
    if (parts.length < 5) {
      errors.push(`Line ${index + 1}: expected at least 5 comma-separated fields.`)
      return
    }
    const x = Math.round(Number(parts[0]))
    const y = Math.round(Number(parts[1]))
    const time = Math.round(Number(parts[2]))
    const objType = Number(parts[3])
    const hitSound = Number(parts[4])
    if (![x, y, time, objType, hitSound].every((n) => Number.isFinite(n))) {
      errors.push(`Line ${index + 1}: invalid numeric fields in '${stripped.slice(0, 60)}'.`)
      return
    }
    if (!(objType & (TYPE_CIRCLE | TYPE_SLIDER | TYPE_SPINNER))) {
      errors.push(`Line ${index + 1}: unrecognized object type bitmask (${objType}).`)
      return
    }
    objects.push(makeObject(stripped, Math.round(x), Math.round(y), Math.round(time), Math.trunc(objType), Math.trunc(hitSound), parts.slice(5)))
  })

  objects.sort((a, b) => a.time - b.time)
  return { objects, errors }
}

export function parseSlider(obj: HitObject): SliderData | null {
  if (obj.kind !== 'slider' || obj.rest.length === 0) return null
  const parts = obj.rest[0].split('|')
  const curveType = parts[0] || 'L'
  const anchors: [number, number][] = [[obj.x, obj.y]]
  for (const pt of parts.slice(1)) {
    if (!pt.includes(':')) continue
    const [pxs, pys] = pt.split(':', 2)
    const px = Number(pxs)
    const py = Number(pys)
    if (Number.isFinite(px) && Number.isFinite(py)) anchors.push([Math.round(px), Math.round(py)])
  }
  let slides = 1
  let length = 0
  if (obj.rest.length >= 2) {
    const s = parseFloat(obj.rest[1])
    if (Number.isFinite(s)) slides = Math.max(1, Math.trunc(s))
  }
  if (obj.rest.length >= 3) {
    const l = parseFloat(obj.rest[2])
    if (Number.isFinite(l)) length = Math.max(0, l)
  }
  return { curve_type: curveType, anchors, slides, length }
}

function bezierPoint(points: [number, number][], t: number): [number, number] {
  const work = points.map((p) => [p[0], p[1]] as [number, number])
  const n = work.length
  for (let r = 1; r < n; r += 1) {
    for (let i = 0; i < n - r; i += 1) {
      work[i] = [
        (1 - t) * work[i][0] + t * work[i + 1][0],
        (1 - t) * work[i][1] + t * work[i + 1][1],
      ]
    }
  }
  return work[0]
}

function sampleBezier(segment: [number, number][], steps = 24): [number, number][] {
  if (segment.length < 2) return segment.map((p) => [p[0], p[1]])
  if (segment.length === 2) return [[segment[0][0], segment[0][1]], [segment[1][0], segment[1][1]]]
  const out: [number, number][] = []
  for (let i = 0; i <= steps; i += 1) out.push(bezierPoint(segment, i / steps))
  return out
}

function samplePerfectCircle(
  p1: [number, number],
  p2: [number, number],
  p3: [number, number],
  steps = 28,
): [number, number][] {
  const [ax, ay] = p1
  const [bx, by] = p2
  const [cx, cy] = p3
  const d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
  if (Math.abs(d) < 1e-4) return [[ax, ay], [bx, by], [cx, cy]]
  const ux =
    ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
  const uy =
    ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
  const r = Math.hypot(ax - ux, ay - uy)
  const a1 = Math.atan2(ay - uy, ax - ux)
  const a2 = Math.atan2(by - uy, bx - ux)
  const a3 = Math.atan2(cy - uy, cx - ux)
  const norm = (a: number) => {
    let v = a
    while (v < 0) v += 2 * Math.PI
    while (v >= 2 * Math.PI) v -= 2 * Math.PI
    return v
  }
  const na1 = norm(a1)
  const na2 = norm(a2)
  const na3 = norm(a3)
  const d2 = (na2 - na1) % (2 * Math.PI)
  const d3 = (na3 - na1) % (2 * Math.PI)
  const sweep = d2 < d3 ? d3 : d3 - 2 * Math.PI
  const out: [number, number][] = []
  for (let i = 0; i <= steps; i += 1) {
    out.push([ux + r * Math.cos(a1 + sweep * (i / steps)), uy + r * Math.sin(a1 + sweep * (i / steps))])
  }
  return out
}

function sampleCatmull(anchors: [number, number][], stepsPerSeg = 16): [number, number][] {
  if (anchors.length < 2) return anchors.map((p) => [p[0], p[1]])
  const pts = anchors.map((p) => [p[0], p[1]] as [number, number])
  const out: [number, number][] = [[pts[0][0], pts[0][1]]]
  const n = pts.length
  for (let i = 0; i < n - 1; i += 1) {
    const p0 = i > 0 ? pts[i - 1] : pts[i]
    const p1 = pts[i]
    const p2 = pts[i + 1]
    const p3 = i + 2 < n ? pts[i + 2] : pts[i + 1]
    for (let s = 1; s <= stepsPerSeg; s += 1) {
      const t = s / stepsPerSeg
      const t2 = t * t
      const t3 = t2 * t
      const x =
        0.5 *
        (2 * p1[0] +
          (-p0[0] + p2[0]) * t +
          (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
          (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
      const y =
        0.5 *
        (2 * p1[1] +
          (-p0[1] + p2[1]) * t +
          (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
          (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
      out.push([x, y])
    }
  }
  return out
}

/** Port of app_backend.osu_parser.sample_slider_curve(). */
export function sampleSliderCurve(slider: SliderData): [number, number][] {
  const anchors = slider.anchors
  const ctype = slider.curve_type
  if (anchors.length < 2) return anchors.map((p) => [p[0], p[1]])

  let pts: [number, number][]
  if (ctype === 'L') {
    pts = anchors.map((p) => [p[0], p[1]])
  } else if (ctype === 'P' && anchors.length === 3) {
    pts = samplePerfectCircle(anchors[0], anchors[1], anchors[2])
  } else if (ctype === 'C' && anchors.length >= 2) {
    pts = sampleCatmull(anchors)
  } else {
    pts = []
    let seg: [number, number][] = [anchors[0]]
    for (let i = 1; i < anchors.length; i += 1) {
      if (anchors[i][0] === anchors[i - 1][0] && anchors[i][1] === anchors[i - 1][1]) {
        const sampled = sampleBezier(seg)
        pts.push(...(pts.length ? sampled.slice(1) : sampled))
        seg = [anchors[i]]
      } else {
        seg.push(anchors[i])
      }
    }
    if (seg.length) {
      const sampled = sampleBezier(seg)
      pts.push(...(pts.length ? sampled.slice(1) : sampled))
    }
  }

  const targetLen = slider.length || 0
  if (targetLen > 0 && pts.length >= 2) {
    const trimmed: [number, number][] = [pts[0]]
    let acc = 0
    for (let i = 1; i < pts.length; i += 1) {
      const segLen = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
      if (acc + segLen >= targetLen) {
        const remain = targetLen - acc
        if (segLen > 1e-6) {
          const ratio = remain / segLen
          trimmed.push([
            pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * ratio,
            pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * ratio,
          ])
        }
        break
      }
      trimmed.push(pts[i])
      acc += segLen
    }
    pts = trimmed
  }
  return pts
}

export function endTime(obj: HitObject, bpm: number | null): number {
  if (obj.kind === 'spinner' && obj.rest.length) {
    const end = Number(obj.rest[0])
    return Number.isFinite(end) ? Math.round(end) : obj.time
  }
  if (obj.kind === 'slider') {
    const data = parseSlider(obj)
    if (data && data.length > 0) {
      const beatLen = bpm && bpm > 0 ? 60000 / bpm : 500
      const pxPerBeat = Math.max(1e-3, 1.4 * 100)
      const dur = (data.length / pxPerBeat) * beatLen * data.slides
      return Math.round(obj.time + Math.max(0, dur))
    }
  }
  return obj.time
}

export function serializeHitObject(obj: HitObject): string {
  return [obj.x, obj.y, obj.time, obj.obj_type, obj.hit_sound, ...obj.rest].join(',')
}

export function serializeHitObjects(objects: HitObject[]): string {
  return [...objects]
    .sort((a, b) => a.time - b.time)
    .map(serializeHitObject)
    .join('\n')
}

export function updateSliderAnchors(obj: HitObject, anchors: [number, number][]): HitObject {
  if (obj.kind !== 'slider' || !obj.rest.length || !anchors.length) return obj
  const headX = Math.round(anchors[0][0])
  const headY = Math.round(anchors[0][1])
  const curveType = obj.rest[0].split('|')[0] || 'B'
  const newCurve = [curveType, ...anchors.slice(1).map(([px, py]) => `${Math.round(px)}:${Math.round(py)}`)].join('|')
  const newRest = [...obj.rest]
  newRest[0] = newCurve
  const updated = makeObject('', headX, headY, obj.time, obj.obj_type, obj.hit_sound, newRest)
  updated.raw = serializeHitObject(updated)
  return updated
}

export function pairMetrics(a: HitObject, b: HitObject): PairMetrics {
  const dx = b.x - a.x
  const dy = b.y - a.y
  const dist = Math.hypot(dx, dy)
  const angle = (Math.atan2(dy, dx) * 180) / Math.PI
  return {
    distance: Math.round(dist * 10) / 10,
    angle: Math.round(angle * 10) / 10,
    dt: b.time - a.time,
  }
}

/** Client-side classification used by the sidebar Type filter + dot color. */
export function classifyPattern(pattern: Pattern): string[] {
  const { objects } = parseHitObjects(String(pattern.hit_objects || ''))
  const kinds = new Set(objects.map((o) => o.kind))
  const tags = new Set((pattern.tags || []).map((t) => String(t).trim().toLowerCase()).filter(Boolean))
  const result = new Set<string>()
  if (kinds.has('circle')) result.add('circle')
  if (kinds.has('slider') || tags.has('slider')) result.add('slider')
  if (kinds.has('spinner') || tags.has('spinner')) result.add('spinner')
  for (const key of ['stream', 'jump', 'tech']) {
    if (tags.has(key)) result.add(key)
  }

  if (objects.length >= 2) {
    let spacingSum = 0
    let spacingCount = 0
    let quickCount = 0
    for (let i = 0; i < objects.length - 1; i += 1) {
      const a = objects[i]
      const b = objects[i + 1]
      if (a.kind !== 'spinner' && b.kind !== 'spinner') {
        spacingSum += Math.hypot(b.x - a.x, b.y - a.y)
        spacingCount += 1
      }
      const bpm = Number(pattern.bpm)
      if (bpm > 0 && b.time - a.time > 0 && b.time - a.time <= (60000 / bpm) * 0.26) quickCount += 1
    }
    const avgSpacing = spacingCount ? spacingSum / spacingCount : 0
    const circles = objects.filter((o) => o.kind === 'circle').length
    if (quickCount >= 4 && circles >= 7 && avgSpacing <= 90) result.add('stream')
    else if (avgSpacing >= 130) result.add('jump')
  }
  return Array.from(result)
}

export function patternDotColor(types: string[], colors: {
  warn: string
  combo1: string
  combo0: string
  combo2: string
  ok: string
  muted: string
}): string {
  if (types.includes('spinner')) return colors.warn
  if (types.includes('stream')) return colors.combo1
  if (types.includes('jump')) return colors.combo0
  if (types.includes('tech')) return colors.combo2
  if (types.includes('slider')) return colors.ok
  return colors.muted
}

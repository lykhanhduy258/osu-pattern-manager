import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
} from 'react'
import type { CanvasHandle, CanvasPrefs, HitObject, PairMetrics, SkinInfo } from '../types'
import { useI18n } from '../lib/i18n'
import { hitsound } from '../lib/audio'
import {
  drawSkinApproachCircle,
  resolveAppliedComboPalette,
  type ActiveSkin,
} from '../lib/skin'
import {
  PLAYFIELD_H,
  PLAYFIELD_W,
  clamp,
  csToDrawRadius,
  endTime,
  pairMetrics,
  parseHitObjects,
  parseSlider,
  serializeHitObject,
  serializeHitObjects,
} from '../lib/osu'
import {
  LITE_PLAYBACK_INTERVAL,
  MAX_NORMAL_DPR,
  clearCurveCache,
  cloneObject,
  computeComboColors,
  hitTestObject,
  readCanvasColors,
  renderStaticToCanvas,
  sliderPoints,
  snapValue,
  toScreen,
  toWorld,
  translateAnchor,
  translateObject,
  viewScale,
  type CanvasColors,
  type StaticSceneParams,
  type ViewState,
} from '../lib/canvasDraw'

const TAU = Math.PI * 2

export interface PatternCanvasProps {
  patternId: string | null
  raw: string
  beforeRaw: string | null
  bpm: number | null
  cs: number
  isLite: boolean
  prefs: CanvasPrefs
  onPrefsChange: (patch: Partial<CanvasPrefs>) => void
  onRawChange: (raw: string) => void
  themeKey: string
  soundEnabled: boolean
  soundVolume: number
  onSoundEnabledChange: (enabled: boolean) => void
  onSoundVolumeChange: (volume: number) => void
  onNotify: (message: string, level?: 'info' | 'ok' | 'warn' | 'error') => void
  skin: ActiveSkin | null
  skinRevision: number
  useSkinComboColors: boolean
  selectedSkin: string
  skins: SkinInfo[]
  onSkinChange: (name: string) => void
}

interface Timeline {
  startMs: number
  endMs: number
}

type DragState =
  | {
      mode: 'pan'
      startX: number
      startY: number
      origPanX: number
      origPanY: number
      moved: boolean
    }
  | {
      mode: 'objects'
      startWX: number
      startWY: number
      baseObjects: HitObject[]
      baseRaw: string
      indices: number[]
      primary: number
      moved: boolean
      shift: boolean
    }
  | {
      mode: 'anchor'
      startWX: number
      startWY: number
      baseObjects: HitObject[]
      baseRaw: string
      objIndex: number
      anchorIdx: number
      origAnchors: [number, number][]
      moved: boolean
    }
  | {
      mode: 'marquee'
      startWX: number
      startWY: number
      curWX: number
      curWY: number
      additive: boolean
    }

function findFirstIndexAtOrAfter(objects: HitObject[], pos: number): number {
  for (let i = 0; i < objects.length; i += 1) {
    if (objects[i].time >= pos - 0.5) return i
  }
  return objects.length
}

const PatternCanvas = forwardRef<CanvasHandle, PatternCanvasProps>(function PatternCanvas(props, ref) {
  const {
    patternId,
    raw,
    beforeRaw,
    bpm,
    cs,
    isLite,
    prefs,
    onPrefsChange,
    onRawChange,
    themeKey,
    soundEnabled,
    soundVolume,
    onSoundEnabledChange,
    onSoundVolumeChange,
    onNotify,
    skin,
    skinRevision,
    useSkinComboColors,
    selectedSkin,
    skins,
    onSkinChange,
  } = props
  const { t } = useI18n()

  /* ----------------------------- React state ----------------------------- */
  const [rev, setRev] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [loop, setLoop] = useState(false)
  const [speed, setSpeed] = useState(1)
  const [playheadUi, setPlayheadUi] = useState(0)
  const [zoomUi, setZoomUi] = useState(100)
  const [cursorUi, setCursorUi] = useState<{ x: number; y: number } | null>(null)
  const [selCountUi, setSelCountUi] = useState(0)
  const [pairUi, setPairUi] = useState<PairMetrics | null>(null)
  const [previewActive, setPreviewActive] = useState(false)

  /* -------------------------------- Refs --------------------------------- */
  const canvasBoxRef = useRef<HTMLDivElement | null>(null)
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const [staticCanvas] = useState<HTMLCanvasElement>(() => document.createElement('canvas'))

  // Latest props mirrored into refs so rAF / native listeners never read stale values.
  const rawPropRef = useRef(raw)
  rawPropRef.current = raw
  const bpmRef = useRef(bpm)
  bpmRef.current = bpm
  const csPropRef = useRef(cs)
  csPropRef.current = cs
  const isLiteRef = useRef(isLite)
  isLiteRef.current = isLite
  const prefsRef = useRef(prefs)
  prefsRef.current = prefs
  const beforeRawRef = useRef(beforeRaw)
  beforeRawRef.current = beforeRaw
  const onRawChangeRef = useRef(onRawChange)
  onRawChangeRef.current = onRawChange
  const onNotifyRef = useRef(onNotify)
  onNotifyRef.current = onNotify
  const tRef = useRef(t)
  tRef.current = t
  const skinRef = useRef(skin)
  skinRef.current = skin
  const useSkinComboColorsRef = useRef(useSkinComboColors)
  useSkinComboColorsRef.current = useSkinComboColors

  // Mutable engine state
  const objectsRef = useRef<HitObject[]>([])
  const currentRawRef = useRef('')
  const previewObjectsRef = useRef<HitObject[] | null>(null)
  const undoRef = useRef<string[]>([])
  const redoRef = useRef<string[]>([])
  const selectedRef = useRef<Set<number>>(new Set())
  const hoverRef = useRef<number | null>(null)
  const viewRef = useRef<ViewState>({ zoom: 1, panX: 0, panY: 0 })
  const sizeRef = useRef({ w: 0, h: 0 })
  const dprRef = useRef(1)
  const timelineRef = useRef<Timeline>({ startMs: 0, endMs: 0 })
  const playheadRef = useRef(0)
  const playingRef = useRef(false)
  const loopRef = useRef(false)
  const speedRef = useRef(1)
  const playAnchorRef = useRef({ pos: 0, now: 0 })
  const soundIndexRef = useRef(0)
  const lastFrameRef = useRef(0)
  const lastUiTickRef = useRef(0)
  const overlapSetRef = useRef<Set<number>>(new Set())
  const dragRef = useRef<DragState | null>(null)
  const spaceHeldRef = useRef(false)
  const rafRef = useRef<number | null>(null)
  const staticDirtyRef = useRef(true)
  const staticColorsRef = useRef<CanvasColors | null>(null)
  const objColorsRef = useRef<string[]>([])

  /* --------------------------- Scheduling --------------------------------- */
  function scheduleFrame(): void {
    if (rafRef.current == null) {
      rafRef.current = window.requestAnimationFrame(frame)
    }
  }

  function markStaticDirty(): void {
    staticDirtyRef.current = true
    scheduleFrame()
  }

  /* --------------------------- Static layer ------------------------------- */
  function renderStatic(): void {
    const size = sizeRef.current
    if (size.w <= 0 || size.h <= 0) return
    const p = prefsRef.current
    const previewObjs = previewObjectsRef.current
    const objects = previewObjs ?? objectsRef.current
    const colors = readCanvasColors()
    const palette = resolveAppliedComboPalette(skinRef.current, useSkinComboColorsRef.current)
    const params: StaticSceneParams = {
      width: size.w,
      height: size.h,
      dpr: dprRef.current,
      view: viewRef.current,
      cs: csPropRef.current,
      bpm: bpmRef.current,
      showGrid: p.show_grid,
      showFlow: p.show_flow,
      showNumbers: p.show_numbers,
      showSpacing: p.show_spacing,
      showGhost: p.show_ghost,
      ghostRaw: beforeRawRef.current || '',
      objects,
      colors,
      previewActive: Boolean(previewObjs),
      lite: isLiteRef.current,
      palette,
      skin: skinRef.current,
    }
    renderStaticToCanvas(staticCanvas, params)
    objColorsRef.current = computeComboColors(objects, palette)
    staticColorsRef.current = colors
  }

  /* --------------------------- Playback engine ----------------------------- */
  function triggerSounds(fromPos: number, toPos: number): void {
    const objs = objectsRef.current
    while (soundIndexRef.current < objs.length && objs[soundIndexRef.current].time <= toPos) {
      const obj = objs[soundIndexRef.current]
      if (obj.time > fromPos) hitsound.play(obj.hit_sound)
      soundIndexRef.current += 1
    }
  }

  function updatePlayback(now: number): void {
    const anchor = playAnchorRef.current
    const currentSpeed = speedRef.current
    const { startMs, endMs } = timelineRef.current
    let pos = anchor.pos + (now - anchor.now) * currentSpeed
    if (pos >= endMs) {
      if (loopRef.current && endMs > startMs) {
        triggerSounds(playheadRef.current, endMs + 1)
        const span = endMs - startMs
        pos = startMs + ((pos - startMs) % span)
        anchor.pos = pos
        anchor.now = now
        playheadRef.current = pos
        soundIndexRef.current = 0
        triggerSounds(startMs - 0.5, pos)
      } else {
        triggerSounds(playheadRef.current, endMs + 1)
        playheadRef.current = endMs
        playingRef.current = false
        setPlaying(false)
        setPlayheadUi(endMs)
        return
      }
    } else {
      triggerSounds(playheadRef.current, pos)
      playheadRef.current = pos
    }
    if (now - lastUiTickRef.current > 90) {
      lastUiTickRef.current = now
      setPlayheadUi(playheadRef.current)
    }
  }

  function frame(now: number): void {
    rafRef.current = null
    if (staticDirtyRef.current) {
      renderStatic()
      staticDirtyRef.current = false
    }
    if (playingRef.current) {
      // Lite mode: throttle visual playback updates to ~30 FPS while keeping
      // the clock accurate (position is always derived from elapsed wall time).
      if (isLiteRef.current && now - lastFrameRef.current < LITE_PLAYBACK_INTERVAL) {
        scheduleFrame()
        return
      }
      lastFrameRef.current = now
      updatePlayback(now)
    }
    drawDynamic()
    if (playingRef.current) scheduleFrame()
  }

  /* --------------------------- Dynamic layer ------------------------------- */
  function drawDynamic(): void {
    const canvas = canvasRef.current
    const size = sizeRef.current
    if (!canvas || size.w <= 0 || size.h <= 0) return
    const dpr = dprRef.current
    const pw = Math.max(1, Math.round(size.w * dpr))
    const ph = Math.max(1, Math.round(size.h * dpr))
    if (canvas.width !== pw) canvas.width = pw
    if (canvas.height !== ph) canvas.height = ph
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const colors = staticColorsRef.current ?? readCanvasColors()
    const view = viewRef.current
    const s = viewScale(view, size.w, size.h)
    const S = (x: number, y: number): [number, number] => toScreen(view, size.w, size.h, x, y)
    const objs = objectsRef.current
    const previewOn = previewObjectsRef.current != null
    const rPx = Math.max(4, csToDrawRadius(csPropRef.current) * s)

    ctx.setTransform(1, 0, 0, 1, 0, 0)
    ctx.clearRect(0, 0, pw, ph)
    ctx.drawImage(staticCanvas, 0, 0)
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

    const strokeObjectOutline = (
      obj: HitObject,
      color: string,
      width: number,
      dash: number[],
      grow: number,
      fillAlpha = 0,
    ) => {
      ctx.save()
      ctx.strokeStyle = color
      ctx.lineWidth = width
      ctx.setLineDash(dash)
      if (obj.kind === 'slider') {
        const pts = sliderPoints(obj).map(([x, y]) => S(x, y))
        if (pts.length >= 2) {
          ctx.beginPath()
          ctx.moveTo(pts[0][0], pts[0][1])
          for (let i = 1; i < pts.length; i += 1) ctx.lineTo(pts[i][0], pts[i][1])
          if (fillAlpha > 0) {
            ctx.fillStyle = color
            ctx.globalAlpha = fillAlpha
            ctx.lineWidth = rPx * 2 + grow
            ctx.lineCap = 'round'
            ctx.lineJoin = 'round'
            ctx.stroke()
            ctx.globalAlpha = 1
            ctx.lineWidth = width
          }
          ctx.stroke()
        }
        const [hx, hy] = S(obj.x, obj.y)
        ctx.beginPath()
        ctx.arc(hx, hy, rPx + grow, 0, TAU)
        ctx.stroke()
      } else if (obj.kind === 'spinner') {
        const [cx, cy] = S(PLAYFIELD_W / 2, PLAYFIELD_H / 2)
        ctx.beginPath()
        ctx.arc(cx, cy, 158 * s + grow, 0, TAU)
        ctx.stroke()
      } else {
        const [cx, cy] = S(obj.x, obj.y)
        ctx.beginPath()
        ctx.arc(cx, cy, rPx + grow, 0, TAU)
        ctx.stroke()
      }
      ctx.restore()
    }

    if (!previewOn) {
      // Timestamp overlap warnings
      if (overlapSetRef.current.size > 0) {
        for (let i = 0; i < objs.length; i += 1) {
          if (overlapSetRef.current.has(Math.round(objs[i].time))) {
            strokeObjectOutline(objs[i], colors.danger, 2.5, [5, 4], 9)
          }
        }
      }

      // Selection outlines
      selectedRef.current.forEach((idx) => {
        const obj = objs[idx]
        if (!obj) return
        strokeObjectOutline(obj, colors.accent, 2, [6, 4], 6, 0.14)
      })

      // Hover outline
      const hover = hoverRef.current
      if (hover != null && !selectedRef.current.has(hover) && objs[hover]) {
        strokeObjectOutline(objs[hover], colors.accent, 1.5, [], 4)
      }

      // Slider anchor handles when exactly one slider is selected
      if (selectedRef.current.size === 1) {
        const idx = Array.from(selectedRef.current)[0]
        const obj = objs[idx]
        if (obj && obj.kind === 'slider') {
          const slider = parseSlider(obj)
          if (slider) {
            ctx.save()
            slider.anchors.forEach(([ax, ay], aIdx) => {
              const [sx, sy] = S(ax, ay)
              ctx.beginPath()
              if (aIdx === 0) {
                ctx.arc(sx, sy, 6, 0, TAU)
              } else {
                ctx.rect(sx - 5, sy - 5, 10, 10)
              }
              ctx.fillStyle = colors.accent
              ctx.fill()
              ctx.lineWidth = 1.5
              ctx.strokeStyle = colors.onAccent
              ctx.stroke()
            })
            ctx.restore()
          }
        }
      }
    }

    // Playback overlays
    if (!previewOn && objs.length > 0) {
      const pos = playheadRef.current
      const comboColors = objColorsRef.current
      let currentIdx = -1
      for (let i = 0; i < objs.length; i += 1) {
        if (objs[i].time <= pos) currentIdx = i
        else break
      }
      const beatLen = bpmRef.current && bpmRef.current > 0 ? 60000 / bpmRef.current : 500
      const preempt = clamp(beatLen * 1.5, 450, 1400)
      for (let i = Math.max(0, currentIdx); i < objs.length; i += 1) {
        const obj = objs[i]
        const dt = obj.time - pos
        if (dt < -10) continue
        if (dt > preempt) break
        if (obj.kind === 'spinner') continue
        const k = clamp(1 - dt / preempt, 0, 1)
        const [cx, cy] = S(obj.x, obj.y)
        const ringRadius = rPx * (1 + 1.25 * k)
        const approachColor = comboColors[i] ?? colors.combo[0]
        ctx.save()
        ctx.globalAlpha = 0.25 + 0.65 * k
        const drewSkinApproach = drawSkinApproachCircle(ctx, skinRef.current, cx, cy, approachColor, ringRadius)
        if (!drewSkinApproach) {
          ctx.strokeStyle = approachColor
          ctx.lineWidth = Math.max(1.5, rPx * 0.12)
          ctx.beginPath()
          ctx.arc(cx, cy, ringRadius, 0, TAU)
          ctx.stroke()
        }
        ctx.restore()
      }
      if (currentIdx >= 0) {
        const cur = objs[currentIdx]
        const isSpinner = cur.kind === 'spinner'
        const [hx, hy] = isSpinner
          ? S(PLAYFIELD_W / 2, PLAYFIELD_H / 2)
          : S(cur.x, cur.y)
        ctx.save()
        ctx.strokeStyle = colors.accent
        ctx.lineWidth = Math.max(2, rPx * 0.14)
        ctx.beginPath()
        ctx.arc(hx, hy, (isSpinner ? 158 * s : rPx) + 7, 0, TAU)
        ctx.stroke()
        ctx.beginPath()
        ctx.arc(hx, hy, Math.max(3.5, rPx * 0.26), 0, TAU)
        ctx.fillStyle = colors.accent
        ctx.fill()
        ctx.lineWidth = 1.5
        ctx.strokeStyle = 'rgba(255,255,255,0.85)'
        ctx.stroke()
        ctx.restore()
      }
    }

    // Marquee selection rectangle
    const drag = dragRef.current
    if (drag && drag.mode === 'marquee') {
      const [x1, y1] = S(Math.min(drag.startWX, drag.curWX), Math.min(drag.startWY, drag.curWY))
      const [x2, y2] = S(Math.max(drag.startWX, drag.curWX), Math.max(drag.startWY, drag.curWY))
      ctx.save()
      ctx.fillStyle = 'rgba(255,255,255,0.06)'
      ctx.fillRect(x1, y1, x2 - x1, y2 - y1)
      ctx.strokeStyle = colors.accent
      ctx.lineWidth = 1.5
      ctx.setLineDash([5, 4])
      ctx.strokeRect(x1, y1, x2 - x1, y2 - y1)
      ctx.restore()
    }
  }

  /* ---------------------------- Sizing / DPR ------------------------------- */
  function applySize(w: number, h: number): void {
    if (w <= 0 || h <= 0) return
    const dpr = isLiteRef.current ? 1 : Math.min(window.devicePixelRatio || 1, MAX_NORMAL_DPR)
    sizeRef.current = { w, h }
    dprRef.current = dpr
    const canvas = canvasRef.current
    if (canvas) {
      const pw = Math.max(1, Math.round(w * dpr))
      const ph = Math.max(1, Math.round(h * dpr))
      if (canvas.width !== pw) canvas.width = pw
      if (canvas.height !== ph) canvas.height = ph
    }
    staticDirtyRef.current = true
    scheduleFrame()
  }

  function measureAndApply(): void {
    const el = canvasBoxRef.current
    if (!el) return
    const rect = el.getBoundingClientRect()
    if (rect.width > 0 && rect.height > 0) applySize(rect.width, rect.height)
  }

  /* ------------------------- Selection & timeline -------------------------- */
  function syncSelectionUi(): void {
    const objs = objectsRef.current
    const sel = Array.from(selectedRef.current).sort((a, b) => a - b)
    setSelCountUi(sel.length)
    if (sel.length === 1 && objs[sel[0]]) {
      const idx = sel[0]
      const cur = objs[idx]
      const neighbor = objs[idx + 1] ?? (idx - 1 >= 0 ? objs[idx - 1] : null)
      setPairUi(neighbor ? pairMetrics(cur, neighbor) : null)
    } else {
      setPairUi(null)
    }
  }

  function setSelection(indices: Iterable<number>): void {
    selectedRef.current = new Set(indices)
    syncSelectionUi()
    scheduleFrame()
  }

  function recomputeTimeline(): void {
    const objs = objectsRef.current
    if (!objs.length) {
      timelineRef.current = { startMs: 0, endMs: 0 }
      playheadRef.current = 0
      setPlayheadUi(0)
      return
    }
    let end = objs[0].time
    for (const o of objs) {
      const e = endTime(o, bpmRef.current)
      if (e > end) end = e
    }
    const start = objs[0].time
    timelineRef.current = { startMs: start, endMs: Math.max(end, start + 400) + 250 }
    const ph = playheadRef.current
    if (ph < start || ph > timelineRef.current.endMs) {
      playheadRef.current = start
      setPlayheadUi(start)
    }
  }

  function stopPlaybackInternal(): void {
    playingRef.current = false
    setPlaying(false)
    playheadRef.current = timelineRef.current.startMs
    setPlayheadUi(timelineRef.current.startMs)
    soundIndexRef.current = 0
    scheduleFrame()
  }

  function loadRawState(nextRaw: string): void {
    if (playingRef.current) {
      playingRef.current = false
      setPlaying(false)
    }
    const parsed = parseHitObjects(nextRaw)
    objectsRef.current = parsed.objects
    currentRawRef.current = nextRaw
    previewObjectsRef.current = null
    setPreviewActive(false)
    selectedRef.current = new Set()
    hoverRef.current = null
    dragRef.current = null
    clearCurveCache()
    syncSelectionUi()
    recomputeTimeline()
    markStaticDirty()
    setRev((v) => v + 1)
  }

  function commitRawText(nextRaw: string, recordUndo = true): void {
    const prevRaw = currentRawRef.current
    if (recordUndo && prevRaw !== nextRaw) {
      undoRef.current.push(prevRaw)
      if (undoRef.current.length > 100) undoRef.current.shift()
      redoRef.current = []
    }
    loadRawState(nextRaw)
    onRawChangeRef.current(nextRaw)
  }

  function finishCanvasEdit(baseRaw: string): void {
    const newRaw = serializeHitObjects(objectsRef.current)
    undoRef.current.push(baseRaw)
    if (undoRef.current.length > 100) undoRef.current.shift()
    redoRef.current = []
    currentRawRef.current = newRaw
    clearCurveCache()
    recomputeTimeline()
    onRawChangeRef.current(newRaw)
    markStaticDirty()
    setRev((v) => v + 1)
  }

  function doUndo(): void {
    const stack = undoRef.current
    if (!stack.length) {
      onNotifyRef.current(tRef.current('toast.nothing_undo'), 'info')
      return
    }
    const prev = stack.pop() as string
    redoRef.current.push(currentRawRef.current)
    loadRawState(prev)
    onRawChangeRef.current(prev)
    onNotifyRef.current(tRef.current('toast.undo'), 'info')
  }

  function doRedo(): void {
    const stack = redoRef.current
    if (!stack.length) {
      onNotifyRef.current(tRef.current('toast.nothing_redo'), 'info')
      return
    }
    const next = stack.pop() as string
    undoRef.current.push(currentRawRef.current)
    loadRawState(next)
    onRawChangeRef.current(next)
    onNotifyRef.current(tRef.current('toast.redo'), 'info')
  }

  function doDeleteSelected(): void {
    const sel = selectedRef.current
    if (!sel.size || previewObjectsRef.current) return
    const remaining = objectsRef.current.filter((_, i) => !sel.has(i))
    commitRawText(serializeHitObjects(remaining))
  }

  function doDuplicateSelected(): void {
    const sel = Array.from(selectedRef.current).sort((a, b) => a - b)
    if (!sel.length || previewObjectsRef.current) return
    const beat = bpmRef.current && bpmRef.current > 0 ? Math.round(60000 / bpmRef.current) : 300
    const offset = Math.max(120, beat)
    const clones: HitObject[] = sel.map((idx) => {
      const clone = cloneObject(objectsRef.current[idx])
      clone.time = clone.time + offset
      clone.raw = serializeHitObject(clone)
      return clone
    })
    const next = [...objectsRef.current.map(cloneObject), ...clones].sort((a, b) => a.time - b.time)
    commitRawText(serializeHitObjects(next))
    const keys = new Set(clones.map((c) => `${c.time}|${c.raw}`))
    const newSel = new Set<number>()
    objectsRef.current.forEach((o, i) => {
      if (keys.has(`${o.time}|${o.raw}`)) newSel.add(i)
    })
    setSelection(newSel)
  }

  /* ----------------------------- Playback API ------------------------------ */
  function togglePlayback(): void {
    if (playingRef.current) {
      const anchor = playAnchorRef.current
      const { startMs, endMs } = timelineRef.current
      const pos = clamp(anchor.pos + (performance.now() - anchor.now) * speedRef.current, startMs, endMs)
      playingRef.current = false
      playheadRef.current = pos
      setPlaying(false)
      setPlayheadUi(pos)
      scheduleFrame()
      return
    }
    const { startMs, endMs } = timelineRef.current
    if (!objectsRef.current.length || endMs <= startMs) return
    let pos = playheadRef.current
    if (pos < startMs || pos >= endMs - 0.5) pos = startMs
    playheadRef.current = pos
    playAnchorRef.current = { pos, now: performance.now() }
    lastFrameRef.current = 0
    lastUiTickRef.current = 0
    playingRef.current = true
    hitsound.unlock()
    soundIndexRef.current = findFirstIndexAtOrAfter(objectsRef.current, pos)
    triggerSounds(pos - 0.5, pos)
    setPlaying(true)
    setPlayheadUi(pos)
    scheduleFrame()
  }

  function seekTo(ms: number): void {
    const { startMs, endMs } = timelineRef.current
    const pos = clamp(ms, startMs, endMs)
    playheadRef.current = pos
    if (playingRef.current) {
      playAnchorRef.current = { pos, now: performance.now() }
      soundIndexRef.current = findFirstIndexAtOrAfter(objectsRef.current, pos)
    }
    setPlayheadUi(pos)
    scheduleFrame()
  }

  function toggleLoop(): void {
    setLoop((prev) => {
      const next = !prev
      loopRef.current = next
      return next
    })
  }

  function changeSpeed(value: number): void {
    if (playingRef.current) {
      const anchor = playAnchorRef.current
      const now = performance.now()
      const pos = anchor.pos + (now - anchor.now) * speedRef.current
      playAnchorRef.current = { pos, now }
    }
    speedRef.current = value
    setSpeed(value)
    scheduleFrame()
  }

  function resetView(): void {
    viewRef.current = { zoom: 1, panX: 0, panY: 0 }
    setZoomUi(100)
    markStaticDirty()
  }

  /* --------------------------- Pointer handlers ---------------------------- */
  function canvasPoint(e: ReactPointerEvent<HTMLCanvasElement>): { cssX: number; cssY: number; wx: number; wy: number; s: number } | null {
    const canvas = canvasRef.current
    const size = sizeRef.current
    if (!canvas || size.w <= 0 || size.h <= 0) return null
    const rect = canvas.getBoundingClientRect()
    const cssX = e.clientX - rect.left
    const cssY = e.clientY - rect.top
    const view = viewRef.current
    const [wx, wy] = toWorld(view, size.w, size.h, cssX, cssY)
    return { cssX, cssY, wx, wy, s: viewScale(view, size.w, size.h) }
  }

  function handlePointerDown(e: ReactPointerEvent<HTMLCanvasElement>): void {
    const canvas = canvasRef.current
    const pt = canvasPoint(e)
    if (!canvas || !pt) return
    canvasBoxRef.current?.focus({ preventScroll: true })
    const { cssX, cssY, wx, wy, s } = pt
    const view = viewRef.current

    if (e.button === 1 || e.button === 2 || (e.button === 0 && spaceHeldRef.current)) {
      e.preventDefault()
      dragRef.current = {
        mode: 'pan',
        startX: cssX,
        startY: cssY,
        origPanX: view.panX,
        origPanY: view.panY,
        moved: false,
      }
      canvas.setPointerCapture(e.pointerId)
      return
    }
    if (e.button !== 0) return
    if (previewObjectsRef.current) return

    const objs = objectsRef.current
    const rWorld = csToDrawRadius(csPropRef.current)
    const additive = e.shiftKey || e.ctrlKey || e.metaKey
    const snap = prefsRef.current.snap_grid || 0

    // 1) Anchor handles of a single selected slider
    const selArr = Array.from(selectedRef.current)
    if (selArr.length === 1 && !additive) {
      const idx = selArr[0]
      const obj = objs[idx]
      if (obj && obj.kind === 'slider') {
        const slider = parseSlider(obj)
        if (slider) {
          const tol = Math.max(4.5, 9 / Math.max(0.2, s))
          for (let a = 0; a < slider.anchors.length; a += 1) {
            const [ax, ay] = slider.anchors[a]
            if (Math.hypot(wx - ax, wy - ay) <= tol) {
              dragRef.current = {
                mode: 'anchor',
                startWX: wx,
                startWY: wy,
                baseObjects: objs.map(cloneObject),
                baseRaw: currentRawRef.current,
                objIndex: idx,
                anchorIdx: a,
                origAnchors: slider.anchors.map((p) => [p[0], p[1]] as [number, number]),
                moved: false,
              }
              canvas.setPointerCapture(e.pointerId)
              scheduleFrame()
              return
            }
          }
        }
      }
    }

    // 2) Object hit test, topmost first
    let hitIdx = -1
    for (let i = objs.length - 1; i >= 0; i -= 1) {
      if (hitTestObject(objs[i], wx, wy, rWorld)) {
        hitIdx = i
        break
      }
    }

    if (hitIdx >= 0) {
      const already = selectedRef.current.has(hitIdx)
      if (additive) {
        const next = new Set(selectedRef.current)
        if (already) next.delete(hitIdx)
        else next.add(hitIdx)
        setSelection(next)
        if (already) return
      } else if (!already) {
        setSelection([hitIdx])
      }
      const indices = Array.from(selectedRef.current).sort((a, b) => a - b)
      dragRef.current = {
        mode: 'objects',
        startWX: wx,
        startWY: wy,
        baseObjects: objs.map(cloneObject),
        baseRaw: currentRawRef.current,
        indices,
        primary: hitIdx,
        moved: false,
        shift: additive,
      }
      void snap
      canvas.setPointerCapture(e.pointerId)
      return
    }

    // 3) Empty space → marquee selection
    dragRef.current = { mode: 'marquee', startWX: wx, startWY: wy, curWX: wx, curWY: wy, additive }
    canvas.setPointerCapture(e.pointerId)
  }

  function handlePointerMove(e: ReactPointerEvent<HTMLCanvasElement>): void {
    const pt = canvasPoint(e)
    if (!pt) return
    const { cssX, cssY, wx, wy, s } = pt
    const rx = Math.round(wx)
    const ry = Math.round(wy)
    setCursorUi((prev) => (prev && prev.x === rx && prev.y === ry ? prev : { x: rx, y: ry }))

    const view = viewRef.current
    const drag = dragRef.current
    if (!drag) {
      if (!previewObjectsRef.current) {
        const objs = objectsRef.current
        const rWorld = csToDrawRadius(csPropRef.current)
        let hit = -1
        for (let i = objs.length - 1; i >= 0; i -= 1) {
          if (hitTestObject(objs[i], wx, wy, rWorld)) {
            hit = i
            break
          }
        }
        if (hit !== hoverRef.current) {
          hoverRef.current = hit
          scheduleFrame()
        }
      }
      return
    }

    const snap = prefsRef.current.snap_grid || 0

    if (drag.mode === 'pan') {
      const dx = cssX - drag.startX
      const dy = cssY - drag.startY
      if (Math.abs(dx) + Math.abs(dy) > 2) drag.moved = true
      view.panX = drag.origPanX - dx / (s || 1)
      view.panY = drag.origPanY - dy / (s || 1)
      markStaticDirty()
      return
    }

    if (drag.mode === 'marquee') {
      drag.curWX = wx
      drag.curWY = wy
      scheduleFrame()
      return
    }

    if (drag.mode === 'objects') {
      const rawDx = wx - drag.startWX
      const rawDy = wy - drag.startWY
      if (!drag.moved && Math.hypot(rawDx, rawDy) * s < 3) return
      drag.moved = true
      hoverRef.current = null
      const primaryOrig = drag.baseObjects[drag.primary]
      if (!primaryOrig) return
      let nx = primaryOrig.x + rawDx
      let ny = primaryOrig.y + rawDy
      if (snap > 0) {
        nx = snapValue(nx, PLAYFIELD_W, snap)
        ny = snapValue(ny, PLAYFIELD_H, snap)
      }
      nx = clamp(nx, 0, PLAYFIELD_W)
      ny = clamp(ny, 0, PLAYFIELD_H)
      const dx = nx - primaryOrig.x
      const dy = ny - primaryOrig.y
      const selSet = new Set(drag.indices)
      objectsRef.current = drag.baseObjects.map((o, i) => (selSet.has(i) ? translateObject(o, dx, dy) : o))
      clearCurveCache()
      markStaticDirty()
      return
    }

    if (drag.mode === 'anchor') {
      const rawDx = wx - drag.startWX
      const rawDy = wy - drag.startWY
      if (!drag.moved && Math.hypot(rawDx, rawDy) * s < 3) return
      drag.moved = true
      hoverRef.current = null
      const base = drag.baseObjects[drag.objIndex]
      if (!base) return
      let movedObj: HitObject
      if (drag.anchorIdx === 0) {
        let nx = base.x + rawDx
        let ny = base.y + rawDy
        if (snap > 0) {
          nx = snapValue(nx, PLAYFIELD_W, snap)
          ny = snapValue(ny, PLAYFIELD_H, snap)
        }
        nx = clamp(nx, 0, PLAYFIELD_W)
        ny = clamp(ny, 0, PLAYFIELD_H)
        movedObj = translateObject(base, nx - base.x, ny - base.y)
      } else {
        const orig = drag.origAnchors[drag.anchorIdx]
        let nx = orig[0] + rawDx
        let ny = orig[1] + rawDy
        if (snap > 0) {
          nx = snapValue(nx, PLAYFIELD_W, snap)
          ny = snapValue(ny, PLAYFIELD_H, snap)
        }
        nx = clamp(nx, 0, PLAYFIELD_W)
        ny = clamp(ny, 0, PLAYFIELD_H)
        movedObj = translateAnchor(base, drag.anchorIdx, [nx, ny])
      }
      objectsRef.current = drag.baseObjects.map((o, i) => (i === drag.objIndex ? movedObj : o))
      clearCurveCache()
      markStaticDirty()
    }
  }

  function handlePointerUp(e: ReactPointerEvent<HTMLCanvasElement>): void {
    const canvas = canvasRef.current
    const drag = dragRef.current
    if (!drag) return
    dragRef.current = null
    if (canvas && canvas.hasPointerCapture(e.pointerId)) {
      canvas.releasePointerCapture(e.pointerId)
    }
    if (drag.mode === 'pan') {
      markStaticDirty()
      return
    }
    if (drag.mode === 'anchor') {
      if (drag.moved) finishCanvasEdit(drag.baseRaw)
      else scheduleFrame()
      return
    }
    if (drag.mode === 'objects') {
      if (!drag.moved) {
        if (!drag.shift) setSelection([drag.primary])
        scheduleFrame()
        return
      }
      finishCanvasEdit(drag.baseRaw)
      return
    }
    if (drag.mode === 'marquee') {
      const minX = Math.min(drag.startWX, drag.curWX)
      const maxX = Math.max(drag.startWX, drag.curWX)
      const minY = Math.min(drag.startWY, drag.curWY)
      const maxY = Math.max(drag.startWY, drag.curWY)
      const draggedEnough = Math.hypot(drag.curWX - drag.startWX, drag.curWY - drag.startWY) > 3
      const next = drag.additive ? new Set(selectedRef.current) : new Set<number>()
      if (draggedEnough) {
        objectsRef.current.forEach((o, i) => {
          const ox = o.kind === 'spinner' ? PLAYFIELD_W / 2 : o.x
          const oy = o.kind === 'spinner' ? PLAYFIELD_H / 2 : o.y
          if (ox >= minX && ox <= maxX && oy >= minY && oy <= maxY) next.add(i)
        })
      }
      setSelection(next)
    }
  }

  function handlePointerLeave(): void {
    setCursorUi(null)
    if (!dragRef.current && hoverRef.current != null) {
      hoverRef.current = null
      scheduleFrame()
    }
  }

  function handleKeyDown(e: ReactKeyboardEvent<HTMLDivElement>): void {
    const target = e.target as HTMLElement | null
    const tag = target?.tagName
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
    const ctrl = e.ctrlKey || e.metaKey
    const key = e.key.toLowerCase()
    if (ctrl && key === 'z') {
      e.preventDefault()
      if (e.shiftKey) doRedo()
      else doUndo()
      return
    }
    if (ctrl && key === 'y') {
      e.preventDefault()
      doRedo()
      return
    }
    if (ctrl && key === 'd') {
      e.preventDefault()
      doDuplicateSelected()
      return
    }
    if (ctrl && key === 'a') {
      e.preventDefault()
      if (previewObjectsRef.current) return
      setSelection(objectsRef.current.map((_, i) => i))
      return
    }
    if (key === 'delete' || key === 'backspace') {
      e.preventDefault()
      doDeleteSelected()
      return
    }
    if (key === 'escape') {
      setSelection([])
    }
  }

  /* -------------------------- Effects & listeners -------------------------- */
  // Reset per-pattern state (declared before the external-raw effect on purpose).
  useEffect(() => {
    undoRef.current = []
    redoRef.current = []
    viewRef.current = { zoom: 1, panX: 0, panY: 0 }
    setZoomUi(100)
    loopRef.current = loopRef.current
    playingRef.current = false
    setPlaying(false)
    playheadRef.current = 0
    soundIndexRef.current = 0
    overlapSetRef.current = new Set()
    setPreviewActive(false)
    hoverRef.current = null
    loadRawState(rawPropRef.current)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [patternId])

  // External raw changes (raw editor, transform apply, extraction...)
  useEffect(() => {
    if (raw === currentRawRef.current) return
    loadRawState(raw)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [raw])

  useEffect(() => {
    markStaticDirty()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prefs.show_grid, prefs.show_flow, prefs.show_numbers, prefs.show_spacing, prefs.show_ghost])

  useEffect(() => {
    markStaticDirty()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cs, beforeRaw, themeKey])

  useEffect(() => {
    recomputeTimeline()
    markStaticDirty()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bpm])

  // Skin load/change, combo-color toggle, tint-cache revision, HD/Lite reload.
  useEffect(() => {
    markStaticDirty()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [skin, skinRevision, useSkinComboColors, isLite])

  // Lite toggle → DPR changes immediately (max 2 on normal, locked to 1 on lite)
  useEffect(() => {
    isLiteRef.current = isLite
    measureAndApply()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isLite])

  // Debounced ResizeObserver for window resizing and splitter dragging
  useEffect(() => {
    const el = canvasBoxRef.current
    if (!el) return
    let timer = 0
    const ro = new ResizeObserver(() => {
      window.clearTimeout(timer)
      timer = window.setTimeout(() => measureAndApply(), 100)
    })
    ro.observe(el)
    measureAndApply()
    return () => {
      window.clearTimeout(timer)
      ro.disconnect()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Wheel zoom (non-passive so the page never scrolls)
  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      const size = sizeRef.current
      if (size.w <= 0 || size.h <= 0) return
      const rect = canvas.getBoundingClientRect()
      const cx = e.clientX - rect.left
      const cy = e.clientY - rect.top
      const view = viewRef.current
      const [wx, wy] = toWorld(view, size.w, size.h, cx, cy)
      const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12
      const nextZoom = clamp(view.zoom * factor, 0.35, 8)
      if (Math.abs(nextZoom - view.zoom) < 1e-4) return
      view.zoom = nextZoom
      const s = viewScale(view, size.w, size.h)
      view.panX = (cx - size.w / 2) / s + PLAYFIELD_W / 2 - wx
      view.panY = (cy - size.h / 2) / s + PLAYFIELD_H / 2 - wy
      setZoomUi(Math.round(nextZoom * 100))
      markStaticDirty()
    }
    canvas.addEventListener('wheel', onWheel, { passive: false })
    return () => canvas.removeEventListener('wheel', onWheel)
  }, [])

  // Hold Space + drag to pan; cleanup rAF on unmount
  useEffect(() => {
    const isTyping = (ev: KeyboardEvent) => {
      const el = ev.target as HTMLElement | null
      const tag = el?.tagName
      return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT'
    }
    const onDown = (ev: KeyboardEvent) => {
      if (ev.code === 'Space' && !isTyping(ev)) spaceHeldRef.current = true
    }
    const onUp = (ev: KeyboardEvent) => {
      if (ev.code === 'Space') spaceHeldRef.current = false
    }
    window.addEventListener('keydown', onDown)
    window.addEventListener('keyup', onUp)
    return () => {
      window.removeEventListener('keydown', onDown)
      window.removeEventListener('keyup', onUp)
      if (rafRef.current != null) {
        window.cancelAnimationFrame(rafRef.current)
        rafRef.current = null
      }
    }
  }, [])

  /* --------------------------- Imperative handle --------------------------- */
  useImperativeHandle(ref, () => ({
    getRaw: () => currentRawRef.current,
    commitObjects: (nextRaw: string, recordUndo = true) => {
      if (nextRaw === currentRawRef.current) return
      commitRawText(nextRaw, recordUndo)
    },
    undo: doUndo,
    redo: doRedo,
    togglePlay: togglePlayback,
    stopPlayback: stopPlaybackInternal,
    deleteSelected: doDeleteSelected,
    setPreview: (previewRaw: string | null) => {
      if (!previewRaw) {
        previewObjectsRef.current = null
        setPreviewActive(false)
        markStaticDirty()
        return
      }
      const parsed = parseHitObjects(previewRaw)
      previewObjectsRef.current = parsed.objects
      setPreviewActive(true)
      markStaticDirty()
    },
    setCs: (value: number) => {
      csPropRef.current = value
      markStaticDirty()
    },
    setOverlapTimes: (times: number[]) => {
      overlapSetRef.current = new Set(times.map((t) => Math.round(t)))
      scheduleFrame()
    },
  }))

  /* --------------------------------- Render -------------------------------- */
  const timeline = timelineRef.current
  const duration = Math.max(0, timeline.endMs - timeline.startMs)
  const hasObjects = objectsRef.current.length > 0
  const cursorStyle = dragRef.current ? 'grabbing' : 'crosshair'

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col bg-canvas-bg" data-rev={rev}>
      {/* Canvas toolbar */}
      <div className="flex flex-wrap items-center gap-1.5 border-b border-border bg-surface px-2 py-1.5">
        <ToggleChip label={t('canvas.grid')} checked={prefs.show_grid} onChange={(v) => onPrefsChange({ show_grid: v })} />
        <ToggleChip label={t('canvas.flow')} checked={prefs.show_flow} onChange={(v) => onPrefsChange({ show_flow: v })} />
        <ToggleChip label={t('canvas.numbers')} checked={prefs.show_numbers} onChange={(v) => onPrefsChange({ show_numbers: v })} />
        <ToggleChip label={t('canvas.spacing')} checked={prefs.show_spacing} onChange={(v) => onPrefsChange({ show_spacing: v })} />
        <ToggleChip label={t('canvas.ghost')} checked={prefs.show_ghost} onChange={(v) => onPrefsChange({ show_ghost: v })} />

        <span className="mx-0.5 h-4 w-px bg-border" />

        <label className="flex items-center gap-1 text-[11px] text-text-muted">
          {t('canvas.snap')}
          <select
            className="select w-auto py-0.5 text-[11px]"
            value={String(prefs.snap_grid)}
            onChange={(e) => onPrefsChange({ snap_grid: Number(e.target.value) })}
          >
            <option value="0">{t('canvas.snap_off')}</option>
            <option value="4">1/4</option>
            <option value="8">1/8</option>
            <option value="12">1/12</option>
            <option value="16">1/16</option>
          </select>
        </label>

        <span className="mx-0.5 h-4 w-px bg-border" />

        <button type="button" className="btn btn-ghost px-1.5 py-0.5 text-[11px]" onClick={doUndo} title="Ctrl+Z">
          ↶ {t('canvas.undo')}
        </button>
        <button type="button" className="btn btn-ghost px-1.5 py-0.5 text-[11px]" onClick={doRedo} title="Ctrl+Y">
          ↷ {t('canvas.redo')}
        </button>
        <button
          type="button"
          className="btn px-1.5 py-0.5 text-[11px]"
          onClick={doDuplicateSelected}
          disabled={selCountUi === 0}
          title="Ctrl+D"
        >
          {t('canvas.dup_obj')}
        </button>
        <button
          type="button"
          className="btn px-1.5 py-0.5 text-[11px]"
          onClick={doDeleteSelected}
          disabled={selCountUi === 0}
          title="Delete"
        >
          {t('canvas.del_obj')}
        </button>
        <button type="button" className="btn btn-ghost px-1.5 py-0.5 text-[11px]" onClick={resetView}>
          {t('canvas.reset_view')}
        </button>

        <span className="mx-0.5 h-4 w-px bg-border" />

        <label
          className="flex min-w-0 items-center gap-1 text-[11px] text-text-muted"
          title={t('skin.quick_label')}
        >
          <span aria-hidden="true">🎨</span>
          <select
            className="select w-auto max-w-[128px] py-0.5 text-[11px]"
            value={selectedSkin}
            onChange={(e) => onSkinChange(e.target.value)}
            aria-label={t('skin.select_label')}
            title={t('skin.select_label')}
          >
            <option value="">{t('skin.default')}</option>
            {selectedSkin && !skins.some((item) => item.name === selectedSkin) ? (
              <option value={selectedSkin}>{selectedSkin}</option>
            ) : null}
            {skins.map((item) => (
              <option key={item.path || item.name} value={item.name}>
                {item.name}
              </option>
            ))}
          </select>
        </label>

        <div className="ml-auto flex items-center gap-2 font-mono text-[10px] text-text-dim">
          {selCountUi > 0 ? (
            <span className="text-text-muted">{t('canvas.selection_info', { count: selCountUi })}</span>
          ) : null}
          {pairUi ? (
            <span>
              {t('canvas.pair_info', { dist: pairUi.distance, angle: pairUi.angle, dt: pairUi.dt })}
            </span>
          ) : null}
          {cursorUi ? <span>{t('canvas.coord', { x: cursorUi.x, y: cursorUi.y })}</span> : null}
          <span>{t('canvas.zoom', { pct: zoomUi })}</span>
        </div>
      </div>

      {/* Canvas viewport */}
      <div
        ref={canvasBoxRef}
        tabIndex={0}
        onKeyDown={handleKeyDown}
        className="relative min-h-0 flex-1 overflow-hidden bg-canvas-bg outline-none"
        style={{ cursor: cursorStyle }}
      >
        <canvas
          ref={canvasRef}
          className="absolute inset-0 h-full w-full"
          style={{ touchAction: 'none' }}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerCancel={handlePointerUp}
          onPointerLeave={handlePointerLeave}
          onContextMenu={(e) => e.preventDefault()}
        />
        {previewActive ? (
          <div
            className="pointer-events-none absolute left-2 top-2 border border-accent bg-accent-soft px-2 py-1 text-[10px] text-text"
            style={{ borderRadius: 'var(--radius-sm)' }}
          >
            {t('transform.preview_active')}
          </div>
        ) : null}
        {!hasObjects && !previewActive ? (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center whitespace-pre-line px-6 text-center text-xs text-text-dim">
            {t('canvas.empty')}
          </div>
        ) : null}
      </div>

      {/* Playback bar */}
      <div className="flex shrink-0 flex-wrap items-center gap-2 border-t border-border bg-surface px-2 py-1.5">
        <button
          type="button"
          className="btn btn-primary min-w-[66px]"
          onClick={togglePlayback}
          disabled={!hasObjects}
        >
          {playing ? `⏸ ${t('playback.pause')}` : `▶ ${t('playback.play')}`}
        </button>
        <button type="button" className="btn" onClick={stopPlaybackInternal}>
          ⏹ {t('playback.stop')}
        </button>
        <button
          type="button"
          className={`btn ${loop ? 'btn-active' : ''}`}
          onClick={toggleLoop}
          aria-pressed={loop}
        >
          ⟳ {t('playback.loop')}
        </button>
        <label className="flex items-center gap-1 text-[11px] text-text-muted">
          {t('playback.speed')}
          <select
            className="select w-auto py-0.5 text-[11px]"
            value={String(speed)}
            onChange={(e) => changeSpeed(Number(e.target.value))}
          >
            <option value="0.5">0.5×</option>
            <option value="0.75">0.75×</option>
            <option value="1">1×</option>
            <option value="1.25">1.25×</option>
            <option value="1.5">1.5×</option>
          </select>
        </label>
        <button
          type="button"
          className={`btn ${soundEnabled ? 'btn-soft' : 'btn-ghost'}`}
          onClick={() => {
            if (!soundEnabled) hitsound.unlock()
            onSoundEnabledChange(!soundEnabled)
          }}
          title={t('playback.sound')}
        >
          {soundEnabled ? `🔊 ${t('playback.sound')}` : `🔇 ${t('playback.mute')}`}
        </button>
        <input
          type="range"
          className="themed-range w-20"
          min={0}
          max={1}
          step={0.01}
          value={soundVolume}
          onChange={(e) => onSoundVolumeChange(Number(e.target.value))}
          aria-label={t('playback.sound')}
          title={`${Math.round(soundVolume * 100)}%`}
        />
        <input
          type="range"
          className="themed-range min-w-[120px] flex-1"
          min={0}
          max={Math.max(1, Math.round(duration))}
          step={1}
          value={Math.max(0, Math.min(Math.round(duration), Math.round(playheadUi - timeline.startMs)))}
          onChange={(e) => seekTo(timeline.startMs + Number(e.target.value))}
          aria-label="Timeline"
          disabled={!hasObjects}
        />
        <span className="whitespace-nowrap font-mono text-[10px] text-text-muted">
          {t('playback.time', {
            cur: Math.max(0, Math.round(playheadUi - timeline.startMs)),
            total: Math.round(duration),
          })}
        </span>
      </div>
    </div>
  )
})

function ToggleChip({
  label,
  checked,
  onChange,
}: {
  label: string
  checked: boolean
  onChange: (value: boolean) => void
}) {
  return (
    <label
      className={`inline-flex cursor-pointer items-center gap-1 border px-1.5 py-0.5 text-[11px] ${
        checked
          ? 'border-accent bg-accent-soft text-text'
          : 'border-border bg-surface text-text-muted hover:bg-surface-hover hover:text-text'
      }`}
      style={{ borderRadius: 'var(--radius-sm)' }}
      title={label}
    >
      <input
        type="checkbox"
        className="themed-check"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
      />
      {label}
    </label>
  )
}

export default PatternCanvas

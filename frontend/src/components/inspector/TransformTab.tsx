import { useEffect, useState, type RefObject } from 'react'
import type { CanvasHandle } from '../../types'
import { callApi } from '../../lib/api'
import { useI18n } from '../../lib/i18n'

interface TransformResult {
  hit_objects: string
  warnings: string[]
}

interface TransformFields {
  rotate_deg: string
  scale_spatial: string
  shift_x: string
  shift_y: string
  flip_h: boolean
  flip_v: boolean
  target_offset: string
  source_bpm: string
  target_bpm: string
  resnap_divisor: string
  bbox_clamp: boolean
  preserve_slider_shape: boolean
  combo_mode: string
  hitsound_mode: string
}

const INITIAL_FIELDS: TransformFields = {
  rotate_deg: '0',
  scale_spatial: '1',
  shift_x: '0',
  shift_y: '0',
  flip_h: false,
  flip_v: false,
  target_offset: '',
  source_bpm: '',
  target_bpm: '',
  resnap_divisor: '0',
  bbox_clamp: true,
  preserve_slider_shape: true,
  combo_mode: 'keep',
  hitsound_mode: 'keep',
}

function parseNum(value: string, fallback: number): number {
  const n = Number(value)
  return Number.isFinite(n) ? n : fallback
}

function parseOptNum(value: string): number | null {
  if (value.trim() === '') return null
  const n = Number(value)
  return Number.isFinite(n) ? n : null
}

interface TransformTabProps {
  patternId: string | null
  workingRaw: string
  canvasRef: RefObject<CanvasHandle | null>
  onNotify: (message: string, level?: 'info' | 'ok' | 'warn' | 'error') => void
}

export function TransformTab({ patternId, workingRaw, canvasRef, onNotify }: TransformTabProps) {
  const { t } = useI18n()
  const [fields, setFields] = useState<TransformFields>(INITIAL_FIELDS)
  const [previewRaw, setPreviewRaw] = useState<string | null>(null)
  const [warnings, setWarnings] = useState<string[]>([])
  const [busy, setBusy] = useState(false)

  // Leaving a pattern / external raw change discards any stale preview state.
  useEffect(() => {
    setPreviewRaw(null)
    setWarnings([])
    canvasRef.current?.setPreview(null)
  }, [patternId, workingRaw, canvasRef])

  const setField = <K extends keyof TransformFields>(key: K, value: TransformFields[K]) => {
    setFields((prev) => ({ ...prev, [key]: value }))
  }

  const buildPayload = () => ({
    hit_objects: workingRaw,
    rotate_deg: parseNum(fields.rotate_deg, 0),
    scale_spatial: Math.max(0.05, parseNum(fields.scale_spatial, 1)),
    shift_x: Math.round(parseNum(fields.shift_x, 0)),
    shift_y: Math.round(parseNum(fields.shift_y, 0)),
    flip_h: fields.flip_h,
    flip_v: fields.flip_v,
    target_offset: parseOptNum(fields.target_offset),
    source_bpm: parseOptNum(fields.source_bpm),
    target_bpm: parseOptNum(fields.target_bpm),
    resnap_divisor: Math.max(0, Math.round(parseNum(fields.resnap_divisor, 0))),
    bbox_clamp: fields.bbox_clamp,
    preserve_slider_shape: fields.preserve_slider_shape,
    combo_mode: fields.combo_mode,
    hitsound_mode: fields.hitsound_mode,
  })

  const runTransform = () => callApi<TransformResult>('apply_transform', buildPayload())

  const handlePreview = async () => {
    if (!workingRaw.trim()) {
      onNotify(t('toast.error', { msg: t('canvas.empty').split('\n')[0] }), 'warn')
      return
    }
    setBusy(true)
    try {
      const res = await runTransform()
      setWarnings(res.warnings || [])
      setPreviewRaw(res.hit_objects)
      canvasRef.current?.setPreview(res.hit_objects)
    } catch (err) {
      onNotify(t('toast.error', { msg: err instanceof Error ? err.message : String(err) }), 'error')
    } finally {
      setBusy(false)
    }
  }

  const handleApply = async () => {
    if (!workingRaw.trim()) return
    setBusy(true)
    try {
      const res: TransformResult = previewRaw
        ? { hit_objects: previewRaw, warnings }
        : await runTransform()
      if (!res.hit_objects.trim()) {
        onNotify(t('toast.error', { msg: t('canvas.empty').split('\n')[0] }), 'error')
        return
      }
      canvasRef.current?.commitObjects(res.hit_objects, true)
      setPreviewRaw(null)
      setWarnings(res.warnings || [])
      onNotify(t('toast.transform_applied'), 'ok')
      if (res.warnings && res.warnings.length) {
        onNotify(res.warnings.join(' · '), 'warn')
      }
    } catch (err) {
      onNotify(t('toast.error', { msg: err instanceof Error ? err.message : String(err) }), 'error')
    } finally {
      setBusy(false)
    }
  }

  const handleCancelPreview = () => {
    setPreviewRaw(null)
    setWarnings([])
    canvasRef.current?.setPreview(null)
  }

  const inputClass = 'input'

  return (
    <div className="space-y-3">
      <h3 className="section-title">{t('transform.title')}</h3>

      <div className="grid grid-cols-2 gap-2">
        <button
          type="button"
          className="btn"
          onClick={() => setField('flip_h', !fields.flip_h)}
          aria-pressed={fields.flip_h}
          style={fields.flip_h ? { borderColor: 'var(--accent)', backgroundColor: 'var(--accent-soft)' } : undefined}
        >
          {t('transform.quick_flip_h')}
        </button>
        <button
          type="button"
          className="btn"
          onClick={() => setField('flip_v', !fields.flip_v)}
          aria-pressed={fields.flip_v}
          style={fields.flip_v ? { borderColor: 'var(--accent)', backgroundColor: 'var(--accent-soft)' } : undefined}
        >
          {t('transform.quick_flip_y')}
        </button>
        <button
          type="button"
          className="btn"
          onClick={() => setField('rotate_deg', String(parseNum(fields.rotate_deg, 0) + 90))}
        >
          {t('transform.quick_rot90')}
        </button>
        <button
          type="button"
          className="btn"
          onClick={() => setField('rotate_deg', String(parseNum(fields.rotate_deg, 0) - 90))}
        >
          {t('transform.quick_rotm90')}
        </button>
      </div>

      <div className="field-row">
        <label className="block">
          <span className="label">{t('transform.rotate')}</span>
          <input
            type="number"
            className={inputClass}
            value={fields.rotate_deg}
            onChange={(e) => setField('rotate_deg', e.target.value)}
          />
        </label>
        <label className="block">
          <span className="label">{t('transform.scale')}</span>
          <input
            type="number"
            step="0.05"
            min="0.1"
            className={inputClass}
            value={fields.scale_spatial}
            onChange={(e) => setField('scale_spatial', e.target.value)}
          />
        </label>
        <label className="block">
          <span className="label">{t('transform.shift_x')}</span>
          <input
            type="number"
            className={inputClass}
            value={fields.shift_x}
            onChange={(e) => setField('shift_x', e.target.value)}
          />
        </label>
        <label className="block">
          <span className="label">{t('transform.shift_y')}</span>
          <input
            type="number"
            className={inputClass}
            value={fields.shift_y}
            onChange={(e) => setField('shift_y', e.target.value)}
          />
        </label>
      </div>

      <div className="flex flex-wrap gap-x-4 gap-y-1.5">
        <label className="flex cursor-pointer items-center gap-2 text-[11px] text-text-muted">
          <input
            type="checkbox"
            className="themed-check"
            checked={fields.flip_h}
            onChange={(e) => setField('flip_h', e.target.checked)}
          />
          {t('transform.mirror_x')}
        </label>
        <label className="flex cursor-pointer items-center gap-2 text-[11px] text-text-muted">
          <input
            type="checkbox"
            className="themed-check"
            checked={fields.flip_v}
            onChange={(e) => setField('flip_v', e.target.checked)}
          />
          {t('transform.mirror_y')}
        </label>
      </div>

      <div className="field-row">
        <label className="block">
          <span className="label">{t('transform.source_bpm')}</span>
          <input
            type="number"
            className={inputClass}
            placeholder="—"
            value={fields.source_bpm}
            onChange={(e) => setField('source_bpm', e.target.value)}
          />
        </label>
        <label className="block">
          <span className="label">{t('transform.target_bpm')}</span>
          <input
            type="number"
            className={inputClass}
            placeholder="—"
            value={fields.target_bpm}
            onChange={(e) => setField('target_bpm', e.target.value)}
          />
        </label>
        <label className="block">
          <span className="label">{t('transform.target_offset')}</span>
          <input
            type="number"
            className={inputClass}
            placeholder="—"
            value={fields.target_offset}
            onChange={(e) => setField('target_offset', e.target.value)}
          />
        </label>
        <label className="block">
          <span className="label">{t('transform.resnap')}</span>
          <select
            className="select"
            value={fields.resnap_divisor}
            onChange={(e) => setField('resnap_divisor', e.target.value)}
          >
            <option value="0">{t('transform.resnap_none')}</option>
            <option value="1">1</option>
            <option value="2">2</option>
            <option value="3">3</option>
            <option value="4">4</option>
            <option value="6">6</option>
            <option value="8">8</option>
            <option value="12">12</option>
            <option value="16">16</option>
          </select>
        </label>
      </div>

      <div className="field-row">
        <label className="block">
          <span className="label">{t('transform.combo_mode')}</span>
          <select
            className="select"
            value={fields.combo_mode}
            onChange={(e) => setField('combo_mode', e.target.value)}
          >
            <option value="keep">{t('transform.combo_keep')}</option>
            <option value="clear_nc">{t('transform.combo_clear')}</option>
            <option value="force_nc_first">{t('transform.combo_first')}</option>
            <option value="nc_every_other">{t('transform.combo_alt')}</option>
          </select>
        </label>
        <label className="block">
          <span className="label">{t('transform.hs_mode')}</span>
          <select
            className="select"
            value={fields.hitsound_mode}
            onChange={(e) => setField('hitsound_mode', e.target.value)}
          >
            <option value="keep">{t('transform.hs_keep')}</option>
            <option value="strip_custom">{t('transform.hs_strip_custom')}</option>
            <option value="strip_all">{t('transform.hs_strip_all')}</option>
          </select>
        </label>
      </div>

      <div className="space-y-1.5">
        <label className="flex cursor-pointer items-center gap-2 text-[11px] text-text-muted">
          <input
            type="checkbox"
            className="themed-check"
            checked={fields.bbox_clamp}
            onChange={(e) => setField('bbox_clamp', e.target.checked)}
          />
          {t('transform.bbox_clamp')}
        </label>
        <label className="flex cursor-pointer items-center gap-2 text-[11px] text-text-muted">
          <input
            type="checkbox"
            className="themed-check"
            checked={fields.preserve_slider_shape}
            onChange={(e) => setField('preserve_slider_shape', e.target.checked)}
          />
          {t('transform.preserve_slider')}
        </label>
      </div>

      {warnings.length > 0 ? (
        <div className="border border-warn bg-surface-alt p-2 text-[11px] text-warn" style={{ borderRadius: 'var(--radius-sm)' }}>
          {warnings.map((w, idx) => (
            <div key={idx}>• {w}</div>
          ))}
        </div>
      ) : null}

      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn" onClick={handlePreview} disabled={busy}>
          {t('transform.preview')}
        </button>
        {previewRaw != null ? (
          <button type="button" className="btn btn-ghost" onClick={handleCancelPreview} disabled={busy}>
            {t('transform.cancel_preview')}
          </button>
        ) : null}
        <button type="button" className="btn btn-primary flex-1" onClick={handleApply} disabled={busy}>
          {t('transform.apply')}
        </button>
      </div>
    </div>
  )
}

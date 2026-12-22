import { useEffect, useState, type RefObject } from 'react'
import type { CanvasHandle, PatternStats } from '../../types'
import { callApi } from '../../lib/api'
import { useI18n } from '../../lib/i18n'

interface RawTabProps {
  patternId: string | null
  workingRaw: string
  canvasRef: RefObject<CanvasHandle | null>
  onNotify: (message: string, level?: 'info' | 'ok' | 'warn' | 'error') => void
}

export function RawTab({ patternId, workingRaw, canvasRef, onNotify }: RawTabProps) {
  const { t } = useI18n()
  const [text, setText] = useState(workingRaw)
  const [validation, setValidation] = useState<{ ok: boolean; message: string; errors: string[] } | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    setText(workingRaw)
  }, [workingRaw, patternId])

  useEffect(() => {
    setValidation(null)
  }, [patternId])

  const handleSyncToCanvas = async () => {
    const trimmed = text.trim()
    if (!trimmed) {
      canvasRef.current?.commitObjects('', true)
      onNotify(t('toast.canvas_synced', { count: 0 }), 'info')
      return
    }
    setBusy(true)
    try {
      const stats = await callApi<PatternStats>('analyze_pattern', { hit_objects: text })
      if (stats.errors && stats.errors.length > 0) {
        setValidation({
          ok: false,
          message: t('raw.valid_err', { errors: stats.errors.length }),
          errors: stats.errors,
        })
        return
      }
      if (stats.count <= 0) {
        setValidation({ ok: false, message: t('raw.valid_err', { errors: 1 }), errors: [t('canvas.empty')] })
        return
      }
      canvasRef.current?.commitObjects(text, true)
      setValidation({ ok: true, message: t('raw.valid_ok', { count: stats.count }), errors: [] })
      onNotify(t('toast.canvas_synced', { count: stats.count }), 'ok')
    } catch (err) {
      onNotify(t('toast.error', { msg: err instanceof Error ? err.message : String(err) }), 'error')
    } finally {
      setBusy(false)
    }
  }

  const handleSyncFromCanvas = () => {
    setText(workingRaw)
    setValidation(null)
  }

  const handleValidate = async () => {
    try {
      const stats = await callApi<PatternStats>('analyze_pattern', { hit_objects: text })
      if (stats.errors && stats.errors.length > 0) {
        setValidation({
          ok: false,
          message: t('raw.valid_err', { errors: stats.errors.length }),
          errors: stats.errors,
        })
      } else if (stats.count <= 0) {
        setValidation({ ok: false, message: t('raw.valid_err', { errors: 1 }), errors: [t('canvas.empty')] })
      } else {
        setValidation({ ok: true, message: t('raw.valid_ok', { count: stats.count }), errors: [] })
      }
    } catch (err) {
      onNotify(t('toast.error', { msg: err instanceof Error ? err.message : String(err) }), 'error')
    }
  }

  const handleCopy = async () => {
    try {
      const ok = await callApi<boolean>('set_clipboard_text', { text })
      if (ok) onNotify(t('toast.copied'), 'ok')
    } catch (err) {
      onNotify(t('toast.error', { msg: err instanceof Error ? err.message : String(err) }), 'error')
    }
  }

  return (
    <div className="flex min-h-0 flex-col gap-2">
      <h3 className="section-title !mb-0">{t('raw.title')}</h3>

      <div className="grid grid-cols-2 gap-1.5">
        <button type="button" className="btn btn-primary" onClick={handleSyncToCanvas} disabled={busy}>
          {t('raw.sync_to_canvas')}
        </button>
        <button type="button" className="btn" onClick={handleSyncFromCanvas}>
          {t('raw.sync_from_canvas')}
        </button>
        <button type="button" className="btn" onClick={handleValidate}>
          {t('raw.validate')}
        </button>
        <button type="button" className="btn" onClick={handleCopy}>
          {t('raw.copy')}
        </button>
      </div>

      <textarea
        className="input min-h-[320px] flex-1 resize-y whitespace-pre font-mono text-[11px] leading-relaxed"
        spellCheck={false}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="x,y,time,type,hitSound,objectParams"
        aria-label={t('raw.title')}
      />

      {validation ? (
        <div
          className={`border p-2 text-[11px] ${
            validation.ok ? 'border-ok text-ok' : 'border-danger text-danger'
          }`}
          style={{ borderRadius: 'var(--radius-sm)' }}
        >
          <div>{validation.message}</div>
          {validation.errors.length > 0 ? (
            <ul className="mt-1 max-h-28 list-disc overflow-y-auto pl-4 font-mono text-[10px]">
              {validation.errors.slice(0, 20).map((err, idx) => (
                <li key={idx}>{err}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      <div className="font-mono text-[10px] text-text-dim">{t('raw.help')}</div>
    </div>
  )
}

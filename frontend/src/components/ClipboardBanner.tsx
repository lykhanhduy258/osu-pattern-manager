import type { ClipboardPayload } from '../types'
import { useI18n } from '../lib/i18n'

interface ClipboardBannerProps {
  payload: ClipboardPayload | null
  busy: boolean
  onLoad: (payload: ClipboardPayload) => void
  onDismiss: () => void
}

/**
 * Safe confirmation banner for Auto Clipboard. Raw hit objects are NEVER
 * loaded into the current pattern until the user explicitly clicks
 * "Nạp vào Pattern" – preventing accidental overwrites.
 */
export function ClipboardBanner({ payload, busy, onLoad, onDismiss }: ClipboardBannerProps) {
  const { t } = useI18n()
  if (!payload) return null

  const hasObjects =
    payload.kind === 'hitobjects' && payload.count > 0 && Boolean((payload.hit_objects || '').trim())
  const timestampOnly = payload.kind === 'editor_timestamp' || payload.kind === 'timestamp_detected'
  const previewLines = (payload.lines || []).slice(0, 3)
  const note = payload.note || (timestampOnly ? t('clipboard.timestamp_note') : '')

  return (
    <div
      role="status"
      className="fixed bottom-4 left-1/2 z-[95] w-[min(720px,92vw)] -translate-x-1/2 border border-border bg-surface px-3 py-2.5 text-xs shadow-2xl"
      style={{ borderRadius: 'var(--radius-sm)', borderLeft: `4px solid ${hasObjects ? 'var(--accent)' : 'var(--warn, #F59E0B)'}` }}
    >
      <div className="flex items-start gap-2.5">
        <span
          className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center text-[10px] font-black"
          style={{ backgroundColor: 'var(--accent)', color: 'var(--on-accent)', borderRadius: '999px' }}
        >
          osu
        </span>
        <div className="min-w-0 flex-1">
          <div className="font-semibold text-text">
            {hasObjects
              ? t('clipboard.detected', { count: payload.count })
              : timestampOnly
                ? t('clipboard.timestamp_title')
                : t('clipboard.empty_title')}
          </div>
          {hasObjects ? (
            <div className="mt-1 max-h-16 overflow-hidden whitespace-pre-wrap break-all font-mono text-[10px] leading-relaxed text-text-dim">
              {previewLines.map((line, idx) => (
                <div key={idx} className="truncate">
                  {line}
                </div>
              ))}
              {payload.count > previewLines.length ? <div>… (+{payload.count - previewLines.length})</div> : null}
            </div>
          ) : null}
          {note ? <div className="mt-1 leading-snug text-text-muted">{note}</div> : null}
        </div>
        <div className="flex shrink-0 flex-col items-stretch gap-1.5">
          {hasObjects ? (
            <button
              type="button"
              className="btn btn-primary whitespace-nowrap"
              disabled={busy}
              onClick={() => onLoad(payload)}
            >
              {busy ? t('clipboard.loading') : t('clipboard.load')}
            </button>
          ) : null}
          <button type="button" className="btn whitespace-nowrap" onClick={onDismiss}>
            {t('clipboard.dismiss')}
          </button>
        </div>
      </div>
    </div>
  )
}

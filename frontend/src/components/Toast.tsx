import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react'
import type { ToastAction, ToastItem } from '../types'

type ToastLevel = ToastItem['level']

interface ToastApi {
  notify: (message: string, level?: ToastLevel, action?: ToastAction) => void
}

const ToastContext = createContext<ToastApi>({
  notify: () => undefined,
})

export function useToast(): ToastApi {
  return useContext(ToastContext)
}

const LEVEL_STYLE: Record<ToastLevel, string> = {
  info: 'border-l-info text-text',
  ok: 'border-l-ok text-text',
  warn: 'border-l-warn text-text',
  error: 'border-l-danger text-text',
}

const LEVEL_DOT: Record<ToastLevel, string> = {
  info: 'bg-info',
  ok: 'bg-ok',
  warn: 'bg-warn',
  error: 'bg-danger',
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([])
  const nextId = useRef(1)
  const timers = useRef<number[]>([])

  const dismiss = useCallback((id: number) => {
    setItems((prev) => prev.filter((t) => t.id !== id))
  }, [])

  const notify = useCallback(
    (message: string, level: ToastLevel = 'info', action?: ToastAction) => {
      if (!message) return
      const id = nextId.current
      nextId.current += 1
      setItems((prev) => {
        const next = [...prev, { id, message, level, action }]
        return next.length > 5 ? next.slice(next.length - 5) : next
      })
      const duration = action ? 9000 : level === 'error' ? 5200 : 3400
      const handle = window.setTimeout(() => {
        setItems((prev) => prev.filter((t) => t.id !== id))
      }, duration)
      timers.current.push(handle)
      if (timers.current.length > 30) {
        timers.current = timers.current.slice(-20)
      }
    },
    [],
  )

  const value = useMemo<ToastApi>(() => ({ notify }), [notify])

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed right-3 top-12 z-[100] flex w-[340px] max-w-[80vw] flex-col gap-2">
        {items.map((t) => (
          <div
            key={t.id}
            role="status"
            onClick={() => dismiss(t.id)}
            className={`pointer-events-auto flex cursor-pointer items-start gap-2 border border-border border-l-4 bg-surface px-3 py-2 text-xs shadow-lg ${LEVEL_STYLE[t.level]}`}
            style={{ borderRadius: 'var(--radius-sm)' }}
          >
            <span className={`mt-1 h-2 w-2 shrink-0 rounded-full ${LEVEL_DOT[t.level]}`} />
            <div className="min-w-0 flex-1">
              <span className="block whitespace-pre-line break-words leading-snug">{t.message}</span>
              {t.action ? (
                <button
                  type="button"
                  className="btn btn-primary mt-1.5 whitespace-nowrap text-[11px]"
                  onClick={(e) => {
                    e.stopPropagation()
                    const action = t.action
                    dismiss(t.id)
                    action?.onClick()
                  }}
                >
                  {t.action.label}
                </button>
              ) : null}
            </div>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

import { createContext, useContext } from 'react'
import type { LocaleCatalog } from '../types'

export type TranslateFn = (key: string, params?: Record<string, string | number>) => string

export interface I18nValue {
  lang: string
  t: TranslateFn
}

export function makeTranslator(catalogs: Record<string, LocaleCatalog>, lang: string): TranslateFn {
  const active = catalogs[lang] || {}
  const fallback = catalogs.en || {}
  return (key, params) => {
    let text = active[key] ?? fallback[key] ?? key
    if (params) {
      for (const [k, v] of Object.entries(params)) {
        text = text.split(`{${k}}`).join(String(v))
      }
    }
    return text
  }
}

export const I18nContext = createContext<I18nValue>({
  lang: 'vi',
  t: (key) => key,
})

export function useI18n(): I18nValue {
  return useContext(I18nContext)
}

export function formatNumber(value: number, digits = 1): string {
  if (!Number.isFinite(value)) return '0'
  const rounded = Math.round(value * 10 ** digits) / 10 ** digits
  return String(rounded)
}

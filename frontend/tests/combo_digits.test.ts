/**
 * Unit tests for the shared osu! combo-digit layout helper.
 *
 * Run from the frontend folder (esbuild ships with Vite):
 *   npx esbuild tests/combo_digits.test.ts --bundle --platform=node --format=cjs --outfile=../build/combo_digits.test.cjs
 *   node ../build/combo_digits.test.cjs
 *
 * The test uses tiny fake image objects: computeComboDigitsLayout never touches
 * the DOM, it only needs the backend-supplied 1x logical sizes.
 */
import assert from 'node:assert/strict'
import {
  OSU_HITCIRCLE_LOGICAL,
  computeComboDigitsLayout,
} from '../src/lib/skin'

type Meta = { logical_w: number; logical_h: number; is_2x: boolean }

function fakeImg(naturalWidth: number, naturalHeight: number): HTMLImageElement {
  return { naturalWidth, naturalHeight, width: naturalWidth, height: naturalHeight } as unknown as HTMLImageElement
}

function close(actual: number, expected: number, label: string): void {
  assert.ok(
    Math.abs(actual - expected) < 1e-9,
    `${label}: expected ${expected}, got ${actual}`,
  )
}

const passed: string[] = []
function test(name: string, fn: () => void): void {
  fn()
  passed.push(name)
  console.log(`ok - ${name}`)
}

/* -------------------------------------------------------------------------- */
/* 1. HitCircleOverlap: positive (+20), zero, negative (-4)                    */
/* -------------------------------------------------------------------------- */

test('overlap +20 pulls digits closer; 0 is neutral; -4 spreads them apart', () => {
  const meta: Record<string, Meta> = {
    '1': { logical_w: 50, logical_h: 60, is_2x: false },
    '0': { logical_w: 50, logical_h: 60, is_2x: false },
  }
  const images: Record<string, HTMLImageElement> = { '1': fakeImg(50, 60), '0': fakeImg(50, 60) }
  const cx = 100
  const cy = 50
  const diameter = 128 // unitScale = 1
  const expectedAdvance: Record<string, number> = { '20': 30, '0': 50, '-4': 54 }
  const expectedTotal: Record<string, number> = { '20': 80, '0': 100, '-4': 104 }

  for (const overlap of [20, 0, -4]) {
    const layout = computeComboDigitsLayout('10', images, meta, overlap, diameter, cx, cy)
    assert.equal(layout.complete, true, `complete for overlap ${overlap}`)
    close(layout.unitScale, 1, 'unitScale')
    close(layout.overlapPx, overlap, 'overlapPx')
    close(layout.totalWidth, expectedTotal[String(overlap)], `totalWidth overlap ${overlap}`)
    close(layout.startX, cx - layout.totalWidth / 2, 'startX')
    close(layout.startX + layout.totalWidth / 2, cx, 'cluster center == cx')
    close(layout.items[0].x, layout.startX, 'first digit starts at startX')
    close(
      layout.items[1].x - layout.items[0].x,
      expectedAdvance[String(overlap)],
      `advance between digits overlap ${overlap}`,
    )
    close(layout.items[0].width, 50, 'digit width')
    close(layout.items[0].height, 60, 'digit height')
    close(layout.items[0].x + layout.items[0].width / 2, layout.items[0].x + 25, 'sanity')
    for (const item of layout.items) {
      close(item.y + item.height / 2, cy, 'vertical center')
      close(item.y, cy - 30, 'y position')
    }
  }

  // Positive overlap gives a strictly smaller gap than zero, negative a larger one.
  const pos = computeComboDigitsLayout('10', images, meta, 20, diameter, cx, cy)
  const zero = computeComboDigitsLayout('10', images, meta, 0, diameter, cx, cy)
  const neg = computeComboDigitsLayout('10', images, meta, -4, diameter, cx, cy)
  assert.ok(pos.items[1].x - pos.items[0].x < zero.items[1].x - zero.items[0].x)
  assert.ok(neg.items[1].x - neg.items[0].x > zero.items[1].x - zero.items[0].x)
  // Ink bounding box of "10" with +20: first digit left .. second digit right, centered on cx.
  const inkLeft = pos.items[0].x
  const inkRight = pos.items[1].x + pos.items[1].width
  close((inkLeft + inkRight) / 2, cx, 'ink bounding box center')
})

/* -------------------------------------------------------------------------- */
/* 2. 1x vs @2x vs Lite-downscaled give identical canvas geometry             */
/* -------------------------------------------------------------------------- */

test('1x, @2x and Lite-downscaled images produce identical x/totalWidth', () => {
  const diameter = 96 // unitScale = 0.75
  const overlap = 6
  const cx = 140
  const cy = 80

  const meta1x: Record<string, Meta> = {
    '1': { logical_w: 50, logical_h: 60, is_2x: false },
    '6': { logical_w: 50, logical_h: 60, is_2x: false },
  }
  const meta2x: Record<string, Meta> = {
    '1': { logical_w: 50, logical_h: 60, is_2x: true },
    '6': { logical_w: 50, logical_h: 60, is_2x: true },
  }
  const img1x = { '1': fakeImg(50, 60), '6': fakeImg(50, 60) }
  const img2x = { '1': fakeImg(100, 120), '6': fakeImg(100, 120) } // orig_w 100 -> logical 50
  const imgLite = { '1': fakeImg(40, 48), '6': fakeImg(40, 48) } // downscaled, logical still 50

  const layout1x = computeComboDigitsLayout('16', img1x, meta1x, overlap, diameter, cx, cy)
  const layout2x = computeComboDigitsLayout('16', img2x, meta2x, overlap, diameter, cx, cy)
  const layoutLite = computeComboDigitsLayout('16', imgLite, meta2x, overlap, diameter, cx, cy)

  const unit = diameter / OSU_HITCIRCLE_LOGICAL
  const expectedDigitW = 50 * unit
  const expectedOverlapPx = 6 * unit
  const expectedTotal = expectedDigitW * 2 - expectedOverlapPx

  for (const [label, layout] of [
    ['1x', layout1x],
    ['@2x', layout2x],
    ['Lite', layoutLite],
  ] as const) {
    assert.equal(layout.complete, true, `${label} complete`)
    close(layout.unitScale, unit, `${label} unitScale`)
    close(layout.overlapPx, expectedOverlapPx, `${label} overlapPx`)
    close(layout.totalWidth, expectedTotal, `${label} totalWidth`)
    close(layout.items[0].width, expectedDigitW, `${label} digit width ignores downscaled pixels`)
    close(layout.items[1].width, expectedDigitW, `${label} digit width`)
    close(layout.items[0].x, layout1x.items[0].x, `${label} item0.x matches 1x`)
    close(layout.items[1].x, layout1x.items[1].x, `${label} item1.x matches 1x`)
    close(layout.startX, layout1x.startX, `${label} startX matches 1x`)
    close(layout.startX + layout.totalWidth / 2, cx, `${label} centered`)
  }
  close(layout1x.items[1].x - layout1x.items[0].x, expectedDigitW - expectedOverlapPx, 'advance')
  // Downscaled pixels (40) must not leak into the drawn width.
  assert.notEqual(layoutLite.items[0].width, 40 * unit)
})

/* -------------------------------------------------------------------------- */
/* 3. 1-, 2- and 3-digit numbers are always centered on cx                     */
/* -------------------------------------------------------------------------- */

test('single, double and triple digit numbers are centered on cx', () => {
  const widths: Record<string, number> = {
    '0': 42, '1': 30, '2': 44, '3': 46, '6': 41, '7': 38,
  }
  const heights: Record<string, number> = {
    '0': 60, '1': 60, '2': 60, '3': 60, '6': 60, '7': 60,
  }
  const meta: Record<string, Meta> = {}
  const images: Record<string, HTMLImageElement> = {}
  for (const d of Object.keys(widths)) {
    meta[d] = { logical_w: widths[d], logical_h: heights[d], is_2x: false }
    images[d] = fakeImg(widths[d], heights[d])
  }
  const diameter = 100
  const unit = diameter / OSU_HITCIRCLE_LOGICAL
  const overlap = 6
  const overlapPx = overlap * unit
  const cx = 200
  const cy = 100

  for (const number of ['7', '10', '16', '123']) {
    const layout = computeComboDigitsLayout(number, images, meta, overlap, diameter, cx, cy)
    assert.equal(layout.complete, true, `${number} complete`)

    const sumWidths = Array.from(number).reduce((sum, ch) => sum + widths[ch] * unit, 0)
    const expectedTotal = sumWidths - Math.max(0, number.length - 1) * overlapPx
    close(layout.totalWidth, expectedTotal, `${number} totalWidth`)
    close(layout.startX, cx - expectedTotal / 2, `${number} startX`)
    close(layout.startX + layout.totalWidth / 2, cx, `${number} cluster center == cx`)

    let cursor = layout.startX
    Array.from(number).forEach((ch, index) => {
      const item = layout.items[index]
      assert.equal(item.char, ch, `${number}[${index}] char`)
      close(item.x, cursor, `${number}[${index}] x`)
      close(item.width, widths[ch] * unit, `${number}[${index}] width`)
      close(item.height, heights[ch] * unit, `${number}[${index}] height`)
      close(item.y + item.height / 2, cy, `${number}[${index}] vertical center`)
      cursor += widths[ch] * unit - overlapPx
    })
  }

  // Three digits with positive vs negative overlap follow the shrink/spread rule.
  const pos = computeComboDigitsLayout('123', images, meta, 20, diameter, cx, cy)
  const neg = computeComboDigitsLayout('123', images, meta, -4, diameter, cx, cy)
  const sum3 = (46 + 44 + 44) * unit // "123" widths: 1=30, 2=44, 3=46 -> 120 logical
  close(pos.totalWidth, 120 * unit - 2 * 20 * unit, '123 +20 totalWidth')
  close(neg.totalWidth, 120 * unit + 2 * 4 * unit, '123 -4 totalWidth')
  assert.ok(sum3 > 0)
  close(pos.startX + pos.totalWidth / 2, cx, '123 +20 centered')
  close(neg.startX + neg.totalWidth / 2, cx, '123 -4 centered')
})

/* -------------------------------------------------------------------------- */
/* 4. Missing sprites / legacy payloads                                        */
/* -------------------------------------------------------------------------- */

test('missing digit sprite flags incomplete layout for text fallback', () => {
  const meta: Record<string, Meta> = {
    '1': { logical_w: 50, logical_h: 60, is_2x: false },
    '0': { logical_w: 50, logical_h: 60, is_2x: false },
  }
  const images: Record<string, HTMLImageElement | null> = { '1': fakeImg(50, 60), '0': null }
  const layout = computeComboDigitsLayout('10', images, meta, 6, 128, 100, 50)
  assert.equal(layout.complete, false)
  assert.deepEqual(layout.missingDigits, ['0'])
  assert.equal(layout.items[1].img, null)
})

test('legacy payload without digitMeta falls back to natural size (and is_2x hint)', () => {
  const images: Record<string, HTMLImageElement> = { '6': fakeImg(41, 60), '1': fakeImg(100, 120) }
  const legacy = computeComboDigitsLayout('6', images, undefined, 0, 128, 50, 50)
  assert.equal(legacy.complete, true)
  close(legacy.items[0].width, 41, 'legacy 1x width')
  close(legacy.items[0].height, 60, 'legacy 1x height')

  const metaHint = { '1': { logical_w: 0, logical_h: 0, is_2x: true } as Meta }
  const hinted = computeComboDigitsLayout('1', images, metaHint, 0, 128, 50, 50)
  assert.equal(hinted.complete, true)
  close(hinted.items[0].width, 50, 'legacy @2x hint halves natural width')
  close(hinted.items[0].height, 60, 'legacy @2x hint halves natural height')
})

/* -------------------------------------------------------------------------- */
/* 5. Scaling with the drawn circle diameter                                   */
/* -------------------------------------------------------------------------- */

test('layout scales linearly with circleDiameter and keeps center', () => {
  const meta: Record<string, Meta> = {
    '1': { logical_w: 50, logical_h: 60, is_2x: false },
    '6': { logical_w: 50, logical_h: 60, is_2x: false },
  }
  const images: Record<string, HTMLImageElement> = { '1': fakeImg(50, 60), '6': fakeImg(50, 60) }
  const cx = 160
  const cy = 90
  const a = computeComboDigitsLayout('16', images, meta, 6, 64, cx, cy)
  const b = computeComboDigitsLayout('16', images, meta, 6, 128, cx, cy)
  close(b.totalWidth, a.totalWidth * 2, 'totalWidth doubles')
  close(b.startX, cx - (cx - a.startX) * 2, 'startX scales around cx')
  close(b.startX + b.totalWidth / 2, cx, 'center stays cx')
  close(b.items[1].x - b.items[0].x, (a.items[1].x - a.items[0].x) * 2, 'advance doubles')
})

console.log(`\n${passed.length} tests passed`)

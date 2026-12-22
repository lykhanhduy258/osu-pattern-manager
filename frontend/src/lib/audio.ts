/**
 * Web Audio API hitsound synthesizer.
 * Runs directly inside WebView2 (near-zero latency, no pygame dependency).
 */

export type HitsoundKind = 'normal' | 'whistle' | 'finish' | 'clap'

export const HS_WHISTLE = 2
export const HS_FINISH = 4
export const HS_CLAP = 8

export class HitsoundSynth {
  private ctx: AudioContext | null = null
  private master: GainNode | null = null
  private noiseBuffer: AudioBuffer | null = null
  private unavailable = false

  enabled = true
  volume = 0.65

  get available(): boolean {
    if (this.unavailable) return false
    return Boolean(this.ctx || window.AudioContext || (window as unknown as { webkitAudioContext?: unknown }).webkitAudioContext)
  }

  private ensureContext(): AudioContext | null {
    if (this.unavailable) return null
    if (!this.ctx) {
      const Ctor =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      if (!Ctor) {
        this.unavailable = true
        return null
      }
      try {
        this.ctx = new Ctor({ latencyHint: 'interactive' })
      } catch {
        try {
          this.ctx = new Ctor()
        } catch {
          this.unavailable = true
          return null
        }
      }
      try {
        this.master = this.ctx.createGain()
        this.master.gain.value = this.enabled ? this.volume : 0
        this.master.connect(this.ctx.destination)
      } catch {
        // No audio output device (or WebView audio unavailable).
        this.unavailable = true
        try {
          this.ctx.close().catch(() => undefined)
        } catch {
          // ignore
        }
        this.ctx = null
        this.master = null
        return null
      }
    }
    if (this.ctx.state === 'suspended') {
      try {
        this.ctx.resume().catch(() => undefined)
      } catch {
        // ignore: playback will simply stay silent
      }
    }
    return this.ctx
  }

  /** Call from a user gesture (play / pointerdown) to unlock audio output. */
  unlock(): void {
    try {
      this.ensureContext()
    } catch {
      this.unavailable = true
    }
  }

  setEnabled(enabled: boolean): void {
    this.enabled = enabled
    if (this.master) this.master.gain.value = enabled ? this.volume : 0
  }

  setVolume(volume: number): void {
    this.volume = Math.max(0, Math.min(1, Number(volume) || 0))
    if (this.master) this.master.gain.value = this.enabled ? this.volume : 0
  }

  private getNoise(ctx: AudioContext): AudioBuffer {
    if (this.noiseBuffer) return this.noiseBuffer
    const length = Math.floor(ctx.sampleRate * 0.25)
    const buffer = ctx.createBuffer(1, length, ctx.sampleRate)
    const data = buffer.getChannelData(0)
    let seed = 42
    for (let i = 0; i < length; i += 1) {
      seed = (seed * 1664525 + 1013904223) >>> 0
      data[i] = (seed / 0xffffffff) * 2 - 1
    }
    this.noiseBuffer = buffer
    return buffer
  }

  play(hitSoundMask = 0): void {
    if (!this.enabled || this.volume <= 0.005) return
    try {
      const ctx = this.ensureContext()
      if (!ctx || !this.master) return

      const kinds: HitsoundKind[] = ['normal']
      if (hitSoundMask & HS_WHISTLE) kinds.push('whistle')
      if (hitSoundMask & HS_FINISH) kinds.push('finish')
      if (hitSoundMask & HS_CLAP) kinds.push('clap')

      for (const kind of kinds) this.playKind(ctx, kind)
    } catch {
      // Never let missing/broken audio hardware crash the UI.
    }
  }

  private playKind(ctx: AudioContext, kind: HitsoundKind): void {
    const now = ctx.currentTime
    const out = ctx.createGain()
    out.gain.value = 0.9
    out.connect(this.master as GainNode)

    if (kind === 'normal') {
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.type = 'sine'
      osc.frequency.setValueAtTime(420, now)
      osc.frequency.exponentialRampToValueAtTime(110, now + 0.07)
      gain.gain.setValueAtTime(0.0001, now)
      gain.gain.linearRampToValueAtTime(0.85, now + 0.003)
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.09)
      osc.connect(gain)
      gain.connect(out)
      osc.start(now)
      osc.stop(now + 0.1)

      // Short click transient
      const click = ctx.createBufferSource()
      click.buffer = this.getNoise(ctx)
      const cg = ctx.createGain()
      cg.gain.setValueAtTime(0.35, now)
      cg.gain.exponentialRampToValueAtTime(0.0001, now + 0.018)
      click.connect(cg)
      cg.connect(out)
      click.start(now)
      click.stop(now + 0.03)
      return
    }

    if (kind === 'whistle') {
      const gain = ctx.createGain()
      gain.gain.setValueAtTime(0.0001, now)
      gain.gain.linearRampToValueAtTime(0.5, now + 0.006)
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.13)
      gain.connect(out)
      for (const [freq, amp] of [
        [2450, 0.6],
        [3675, 0.28],
      ] as const) {
        const osc = ctx.createOscillator()
        const og = ctx.createGain()
        osc.type = 'sine'
        osc.frequency.setValueAtTime(freq, now)
        og.gain.value = amp
        osc.connect(og)
        og.connect(gain)
        osc.start(now)
        osc.stop(now + 0.14)
      }
      return
    }

    if (kind === 'finish') {
      const gain = ctx.createGain()
      gain.gain.setValueAtTime(0.95, now)
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.2)
      gain.connect(out)

      const noise = ctx.createBufferSource()
      noise.buffer = this.getNoise(ctx)
      noise.connect(gain)
      noise.start(now)
      noise.stop(now + 0.22)

      const osc = ctx.createOscillator()
      const og = ctx.createGain()
      osc.type = 'triangle'
      osc.frequency.setValueAtTime(200, now)
      osc.frequency.exponentialRampToValueAtTime(70, now + 0.16)
      og.gain.value = 0.55
      osc.connect(og)
      og.connect(gain)
      osc.start(now)
      osc.stop(now + 0.2)
      return
    }

    // clap
    const gain = ctx.createGain()
    gain.gain.setValueAtTime(0.0001, now)
    gain.gain.linearRampToValueAtTime(0.9, now + 0.002)
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.085)
    gain.connect(out)

    const noise = ctx.createBufferSource()
    noise.buffer = this.getNoise(ctx)
    const filter = ctx.createBiquadFilter()
    filter.type = 'bandpass'
    filter.frequency.value = 1600
    filter.Q.value = 0.8
    noise.connect(filter)
    filter.connect(gain)
    noise.start(now)
    noise.stop(now + 0.1)
  }
}

export const hitsound = new HitsoundSynth()

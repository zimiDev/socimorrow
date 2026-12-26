// PCG32 (XSH-RR 64/32): port of backend/app/engine/rng.py.
// The hot path (nextU32) uses 32-bit halves; seeding and fork use BigInt.
const MASK64 = (1n << 64n) - 1n
const MULT_HI = 0x5851f42d, MULT_LO = 0x4c957f2d // 6364136223846793005
const TWO32 = 4294967296

export function splitmix64 (value) {
  let z = (value + 0x9E3779B97F4A7C15n) & MASK64
  z = ((z ^ (z >> 30n)) * 0xBF58476D1CE4E5B9n) & MASK64
  z = ((z ^ (z >> 27n)) * 0x94D049BB133111EBn) & MASK64
  return z ^ (z >> 31n)
}

export function fnv1a64 (text) {
  let h = 0xCBF29CE484222325n
  for (const byte of new TextEncoder().encode(text)) h = ((h ^ BigInt(byte)) * 0x100000001B3n) & MASK64
  return h
}

// High 32 bits of the unsigned 32x32 product.
function mulHi (a, b) {
  const a0 = a & 0xffff, a1 = a >>> 16, b0 = b & 0xffff, b1 = b >>> 16
  const t = a1 * b0 + ((a0 * b0) >>> 16)
  const u = a0 * b1 + (t & 0xffff)
  return (a1 * b1 + (t >>> 16) + (u >>> 16)) >>> 0
}

export class PCG32 {
  constructor (seed, seq = 54) {
    this.seed = BigInt(seed) & MASK64
    this.seq = BigInt(seq) & MASK64
    const inc = ((this.seq << 1n) | 1n) & MASK64
    this.incHi = Number(inc >> 32n)
    this.incLo = Number(inc & 0xffffffffn)
    this.hi = 0
    this.lo = 0
    this.spare = null
    this.nextU32()
    const state = (((BigInt(this.hi) << 32n) | BigInt(this.lo)) + this.seed) & MASK64
    this.hi = Number(state >> 32n)
    this.lo = Number(state & 0xffffffffn)
    this.nextU32()
  }

  nextU32 () {
    const hi = this.hi, lo = this.lo
    // state = old * MULT + inc (mod 2^64)
    const productLo = Math.imul(lo, MULT_LO) >>> 0
    const productHi = (mulHi(lo, MULT_LO) + Math.imul(lo, MULT_HI) + Math.imul(hi, MULT_LO)) >>> 0
    const sumLo = productLo + this.incLo
    this.lo = sumLo >>> 0
    this.hi = (productHi + this.incHi + (sumLo >= TWO32 ? 1 : 0)) >>> 0
    // xorshifted = (((old >> 18) ^ old) >> 27), low 32 bits
    const xLo = (((lo >>> 18) | (hi << 14)) ^ lo) >>> 0
    const xHi = ((hi >>> 18) ^ hi) >>> 0
    const xorshifted = ((xLo >>> 27) | (xHi << 5)) >>> 0
    const rot = hi >>> 27
    return ((xorshifted >>> rot) | (xorshifted << ((32 - rot) & 31))) >>> 0
  }

  random () { return this.nextU32() / TWO32 }

  uniform (low, high) { return low + (high - low) * this.random() }

  bounded (n) {
    if (!(n > 0 && n <= 0xffffffff)) throw new Error('bound must be in [1, 2**32 - 1]')
    const threshold = (TWO32 - n) % n
    for (;;) {
      const value = this.nextU32()
      if (value >= threshold) return value % n
    }
  }

  randint (low, high) { return low + this.bounded(high - low + 1) }

  choice (items) { return items[this.bounded(items.length)] }

  weightedIndex (weights) {
    const total = fsum(weights)
    if (!(total > 0)) throw new Error('weights must have a positive sum')
    const point = this.random() * total
    let acc = 0
    for (let i = 0; i < weights.length; i++) {
      acc += weights[i]
      if (point < acc) return i
    }
    return weights.reduce((last, w, i) => (w > 0 ? i : last), 0)
  }

  shuffle (items) {
    for (let i = items.length - 1; i > 0; i--) {
      const j = this.bounded(i + 1)
      const t = items[i]; items[i] = items[j]; items[j] = t
    }
  }

  gauss (mean = 0, std = 1) {
    let z
    if (this.spare !== null) {
      z = this.spare
      this.spare = null
    } else {
      const u1 = 1 - this.random()
      const u2 = this.random()
      const radius = Math.sqrt(-2 * Math.log(u1))
      z = radius * Math.cos(2 * Math.PI * u2)
      this.spare = radius * Math.sin(2 * Math.PI * u2)
    }
    return mean + std * z
  }

  gamma (shape) {
    if (!(shape > 0)) throw new Error('gamma shape must be positive')
    if (shape < 1) {
      const u = 1 - this.random()
      return this.gamma(shape + 1) * u ** (1 / shape)
    }
    const d = shape - 1 / 3
    const c = 1 / Math.sqrt(9 * d)
    for (;;) {
      const x = this.gauss()
      let v = 1 + c * x
      if (v <= 0) continue
      v = v * v * v
      const u = 1 - this.random()
      if (Math.log(u) < 0.5 * x * x + d - d * v + d * Math.log(v)) return d * v
    }
  }

  beta (a, b) {
    const x = this.gamma(a)
    const y = this.gamma(b)
    return x + y > 0 ? x / (x + y) : 0.5
  }

  fork (streamId) {
    const sid = typeof streamId === 'string' ? fnv1a64(streamId) : BigInt(streamId) & MASK64
    const childSeed = splitmix64(this.seed ^ splitmix64(sid))
    const childSeq = splitmix64(childSeed ^ splitmix64(this.seq))
    return new PCG32(childSeed, childSeq)
  }
}

// Neumaier compensated sum: what CPython >= 3.12 sum() does for floats.
export function fsum (values) {
  let total = 0, c = 0
  for (const x of values) {
    const t = total + x
    c += Math.abs(total) >= Math.abs(x) ? (total - t) + x : (x - t) + total
    total = t
  }
  return total + c
}

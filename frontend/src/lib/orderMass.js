// Planning estimates, not measured packaging weights or carrier billing weights.
const tareGrams = { 100: 110, 250: 200, 500: 320, 1000: 500 }

export function estimatedMassGrams(items) {
  if (!items?.length) return null
  let grams = 0
  for (const item of items) {
    const volume = Number(item.volume)
    const count = Number(item.count)
    if (!tareGrams[volume] || !Number.isInteger(count) || count <= 0) return null
    grams += count * (volume * 0.92 + tareGrams[volume])
  }
  return Math.round(grams)
}

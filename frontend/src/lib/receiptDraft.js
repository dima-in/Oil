const norm = s => s.toLowerCase().replaceAll('ё', 'е')
const number = '(\\d+(?:[ \\u00a0]\\d{3})*(?:[.,]\\d+)?)'
const value = s => s?.replace(/\s/g, '').replace(',', '.') || ''
const first = (text, pattern) => value(text.match(new RegExp(pattern, 'u'))?.[1])
const words = s => norm(s).match(/[а-яa-z]+/gu) || []
const stem = w => /^л(ен|ьн)/u.test(w) ? 'лен' : w.slice(0, 4)
const tokens = s => words(s).filter(w => !/^(семен|семян|масл)/u.test(w)).map(stem)

function unique(rows, field, text) {
  const input = new Set(tokens(text))
  const hits = rows.filter(r => {
    const terms = tokens(r[field])
    return terms.length && terms.every(w => input.has(w))
  })
  return hits.length === 1 ? hits[0] : null
}

export function receiptDraft(raw, seeds, profiles) {
  const text = norm(raw)
  const deliveryPattern = '(?:доставк[аиуы]|доставкой)\\s*[:=—-]?\\s*' + number
  const delivery = first(text, deliveryPattern)
  const goodsText = text.replace(new RegExp(deliveryPattern, 'u'), ' ')
  const kg = first(goodsText, number + '\\s*(?:кг|килограмм)')
  const perKg = first(goodsText, 'по\\s+' + number) ||
    first(goodsText, number + '\\s*(?:₽|руб(?:лей|ля|ль)?\\.?)?\\s*(?:/|за)\\s*кг')
  const total = first(goodsText, '(?:всего за|на сумму|за)\\s+' + number) ||
    first(goodsText, number + '\\s*(?:₽|руб)')
  const material = unique(seeds, 'name', text)?.name || ''
  const profile = unique(profiles, 'oil_name', text)?.id || ''
  return { material, profile, kg, delivery: delivery || (/без доставки|самовывоз|доставка бесплатно/u.test(text) ? '0' : ''),
    goods: perKg ? (kg ? String(Math.round(Number(kg) * Number(perKg) * 100) / 100) : '') : total }
}

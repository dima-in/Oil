import { readFile, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { createHash } from 'node:crypto'

// FastAPI renders its own HTML. Publish the complete stylesheet for each page,
// in Vite's cascade order, without guessing the names of its shared chunks.
export function productionStyles() {
  return {
    name: 'production-page-styles',
    async writeBundle({ dir }) {
      for (const page of ['index', 'shop']) {
        const html = await readFile(join(dir, page + '.html'), 'utf8')
        const sheets = [...html.matchAll(/<link\b[^>]*>/g)]
          .map(([tag]) => tag.includes('rel="stylesheet"') && tag.match(/href="(\/static\/[^"]+\.css)"/)?.[1]).filter(Boolean)
        const css = (await Promise.all(sheets.map(url => readFile(join(dir, url.slice(1)), 'utf8')))).join('\n')
        for (const family of ['amatic-sc-cyrillic-700-normal', 'lora-cyrillic-400-normal']) {
          const face = css.match(/@font-face\s*\{[^}]+\}/g)?.find(rule => rule.includes(family + '.woff2'))
          if (!face || !/unicode-range:[^;}]*U\+0?400-0?45F/i.test(face)) throw Error(page + ': missing Cyrillic face ' + family)
          const font = await readFile(join(dir, 'static', family + '.woff2'))
          if (font.toString('ascii', 0, 4) !== 'wOF2') throw Error('Invalid font: ' + family)
        }
        const js = await readFile(join(dir, 'static', page + '.js'))
        await writeFile(join(dir, 'static', page + '.page.css'), css)
        await writeFile(join(dir, 'static', page + '.version'), createHash('sha256').update(js).update(css).digest('hex').slice(0, 16))
      }
    }
  }
}

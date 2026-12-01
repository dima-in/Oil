import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import SeedReceipts from './SeedReceipts'

const empty = { kind: 'seed', name: '', balance: '', minimum: '', target: '', price: '' }
const fmt = n => Number(n).toLocaleString('ru-RU')

export default function MaterialStock({ editable, reminder = false }) {
  const [rows, setRows] = useState(null)
  const [form, setForm] = useState(empty)
  const [editing, setEditing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => { api.crm.materials().then(setRows).catch(e => setError(e.message)) }, [])
  const low = (rows || []).filter(r => r.buy_qty > 0)
  const budget = low.reduce((s, r) => s + Number(r.budget || 0), 0)
  const unit = form.kind === 'pack' ? 'шт.' : 'кг'
  const set = key => e => setForm({ ...form, [key]: e.target.value })
  async function save(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      setRows(await api.crm.saveMaterial(form))
      setForm(empty)
      setEditing(false)
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  if (reminder) return low.length ? <Link className="notice" to="/production">Пора закупить материалы: {low.length} поз. Открыть склад →</Link> : null
  return <section className="section-card page-stack">
    <h2 className="crm-block__title">Склад семян и тары</h2>
    {error && <p role="alert">{error}</p>}
    {rows && <p>{low.length ? `К закупке: ${fmt(budget)} ₽ по известным ценам${low.some(r => r.price == null) ? ' (не все цены заполнены)' : ''}.` : 'Нет позиций к закупке.'}</p>}
    {(rows || []).map(r => {
      const u = r.kind === 'pack' ? 'шт.' : 'кг'
      return <div key={r.kind + ':' + r.name}>
        <strong>{r.name}</strong> · {fmt(r.balance)} {u} · порог {fmt(r.minimum)} · цель {fmt(r.target)}
        <div>{r.price == null ? 'Цена не указана' : `${fmt(r.price)} ₽/${u}`}
          {r.buy_qty > 0 && <strong> · Закупить {fmt(r.buy_qty)} {u}{r.budget != null && ` на ${fmt(r.budget)} ₽`}</strong>}</div>
        {editable && <button className="ios-button secondary" onClick={() => { setForm({...r, price: r.price ?? ''}); setEditing(true) }}>Изменить</button>}
      </div>
    })}
    {editable && <form className="page-stack" onSubmit={save}>
      <h3>{editing ? 'Изменить остаток и нормы' : 'Добавить материал'}</h3>
      <div className="settings-grid">
        <label>Вид<select className="ios-input" disabled={editing} value={form.kind} onChange={set('kind')}><option value="seed">Семена</option><option value="pack">Тара</option></select></label>
        <label>Название<input className="ios-input" required disabled={editing} maxLength={100} value={form.name} onChange={set('name')} /></label>
        {Object.entries({ balance: 'Фактический остаток', minimum: 'Напомнить при остатке', target: 'Пополнить до', price: 'Закупочная цена' }).map(([k, label]) =>
          <label key={k}>{label}, {k === 'price' ? '₽/' : ''}{unit}<input className="ios-input" type="number" min="0"
            step={k === 'price' ? '.01' : form.kind === 'pack' ? '1' : '.001'} required={k !== 'price'} value={form[k]} onChange={set(k)} /></label>)}
      </div>
      <button disabled={busy} className="ios-button primary">Сохранить</button>
      {editing && <button type="button" className="ios-button secondary" onClick={() => {setEditing(false); setForm(empty)}}>Отмена</button>}
    </form>}
    {rows && <SeedReceipts editable={editable} seeds={rows.filter(r => r.kind === 'seed')} reload={async () => setRows(await api.crm.materials())} />}
  </section>
}

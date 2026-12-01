import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { receiptDraft } from '../lib/receiptDraft'

const blank = () => ({ material: '', profile: '', kg: '', goods: '', delivery: '0', token: crypto.randomUUID() })

export default function SeedReceipts({ seeds, reload, editable }) {
  const [rows, setRows] = useState([])
  const [profiles, setProfiles] = useState([])
  const [form, setForm] = useState(blank)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [text, setText] = useState('')
  const [review, setReview] = useState(false)
  useEffect(() => {
    api.crm.purchases().then(setRows).catch(e => setError(e.message))
    if (editable) api.getProductionProfiles().then(setProfiles).catch(e => setError(e.message))
  }, [editable])
  const bind = k => ({value: form[k], onChange: e => setForm({...form, [k]: e.target.value})})
  const price = (+form.goods + +form.delivery) / +form.kg
  async function receive(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      setRows(await api.crm.receiveSeeds(form))
      setForm(blank())
      setText('')
      setReview(false)
      await reload()
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  return <section className="page-stack">
    <h3>Приход семян</h3>
    {error && <p role="alert">{error}</p>}
    {editable && <form className="page-stack" onSubmit={receive}>
      <p>Семена расходуются по очереди прихода при записи отжима. Цена в профиле меняется, когда заканчивается старая партия. Для общей доставки укажите только долю этой партии.</p>
      <label className="field">Опишите закупку своими словами
        <textarea className="ios-input" rows={2} value={text} disabled={busy}
          placeholder="Лён 25 кг по 120 ₽, доставка 500 ₽"
          onChange={e => {setText(e.target.value); setReview(false)}} /></label>
      <button type="button" className="ios-button secondary" disabled={!text.trim() || busy}
        onClick={() => {setForm({...form, ...receiptDraft(text, seeds, profiles)}); setReview(true)}}>Разобрать</button>
      {!review && <button type="button" className="ios-button secondary" onClick={() => {setForm(blank()); setReview(true)}}>Заполнить вручную</button>}
      {review && <>
      <p>Проверьте партию перед записью. Если доставки не было, укажите 0 ₽.</p>
      <fieldset className="settings-grid" disabled={busy}>
        <label>Материал склада<select required className="ios-input" {...bind('material')}><option value="">Выберите семена</option>
          {seeds.map(s => <option key={s.name}>{s.name}</option>)}</select></label>
        <label>Профиль масла<select required className="ios-input" {...bind('profile')}><option value="">Выберите масло</option>
          {profiles.map(p => <option key={p.id} value={p.id}>{p.oil_name}</option>)}</select></label>
        {Object.entries({kg:'Вес, кг',goods:'За все семена, ₽',delivery:'Доставка партии, ₽'}).map(([k,label]) =>
          <label key={k}>{label}<input required className="ios-input" type="number" min={k === 'kg' ? '.001' : k === 'goods' ? '.01' : '0'}
            step={k === 'kg' ? '.001' : '.01'} {...bind(k)} /></label>)}
      </fieldset>
      {form.goods && Number.isFinite(price) && <strong>С доставкой: {price.toLocaleString('ru-RU',{maximumFractionDigits:2})} ₽/кг</strong>}
      <button className="ios-button primary" disabled={busy}>Подтвердить приход</button>
      </>}
    </form>}
    {rows.length > 0 && <details><summary>Последние закупки</summary>{rows.map(r => <p key={r.id}>
      {String(r.received_at).slice(0,10)} · {r.material} → {r.oil_name}: {r.kg} кг · семена {r.goods} ₽ + доставка {r.delivery} ₽ · {r.price} ₽/кг
    </p>)}</details>}
  </section>
}

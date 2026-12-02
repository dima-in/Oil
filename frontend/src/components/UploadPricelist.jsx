import { useState } from 'react'
import { api } from '../lib/api'

export default function UploadPricelist() {
  const [uploading, setUploading] = useState(false)
  const [result, setResult] = useState('')
  const [error, setError] = useState('')
  const [rows, setRows] = useState(null)

  const handleUpload = async (event) => {
    event.preventDefault()
    setUploading(true)
    setError('')
    setResult('')
    setRows(null)

    const file = event.target.pdf_file.files[0]

    if (!file) {
      setError('Выберите файл.')
      setUploading(false)
      return
    }

    const formData = new FormData()
    formData.append('pdf_file', file)

    try {
      if (/\.(png|jpe?g)$/i.test(file.name)) {
        const response = await api.previewPriceImage(formData)
        setRows(response.rows)
        return
      }
      const response = await api.uploadPricelist(formData)
      setResult(response?.message || 'Прайс-лист успешно загружен.')
    } catch (uploadError) {
      setError(uploadError.message)
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="page-stack page-stack--compact">
      <div>
        <h2 className="section-head__title">Загрузка прайс-листа</h2>
        <p className="section-head__text">
          Для PNG/JPG проверьте распознанные цены перед сохранением. Для PDF, CSV и XLSX импорт заменяет список.
        </p>
      </div>

      <form onSubmit={handleUpload} className="form-stack">
        <label className="upload-dropzone">
          <span className="upload-dropzone__title">Выберите файл</span>
          <span className="upload-dropzone__text">
            Снимок таблицы PNG/JPG с видимой сеткой или PDF, CSV, XLSX.
          </span>
          <input
            type="file"
            name="pdf_file"
            accept=".pdf,.csv,.xlsx,.png,.jpg,.jpeg"
            onChange={() => {setRows(null); setResult(''); setError('')}}
            disabled={uploading}
            className="upload-dropzone__input"
            required
          />
        </label>

        {error ? <div className="notice notice--error">{error}</div> : null}
        {result ? <div className="notice notice--success">{result}</div> : null}

        <button type="submit" disabled={uploading} className="ios-button">
          {uploading ? 'Загрузка...' : 'Загрузить прайс-лист'}
        </button>
      </form>
      {rows && <form className="form-stack" onSubmit={async e => {
        e.preventDefault(); setUploading(true); setError('')
        try {setResult((await api.confirmPriceImage(rows)).message); setRows(null)}
        catch (err) {setError(err.message)} finally {setUploading(false)}
      }}>
        <strong>Сверьте с оригиналом: {rows.length} позиций. Остальные цены не изменятся.</strong>
        <div className="table-wrap"><table><thead><tr><th>Масло</th><th>мл</th><th>₽</th><th /></tr></thead>
          <tbody>{rows.map((row,i) => <tr key={i}>{['oil_name','volume','price'].map(k =>
            <td key={k}><input required aria-label={k} type={k==='oil_name'?'text':'number'} min="1" value={row[k]}
              onChange={e => setRows(rows.map((r,j) => j===i ? {...r,[k]:e.target.value} : r))} /></td>)}
            <td><button type="button" onClick={() => setRows(rows.filter((_,j)=>j!==i))}>Убрать</button></td></tr>)}</tbody></table></div>
        <button type="button" onClick={() => setRows([...rows,{oil_name:'',volume:'',price:''}])}>Добавить пропущенную позицию</button>
        <button className="ios-button primary" disabled={!rows.length || uploading}>Сохранить проверенные цены</button>
      </form>}
    </div>
  )
}

import { useState } from 'react'

const files = { Android: 'OilPress.apk', Windows: 'OilPress-setup.exe' }

export default function DownloadApp() {
  const platform = navigator.userAgentData?.platform || navigator.userAgent
  const preferred = /android/i.test(platform) ? 'Android' : /windows/i.test(platform) ? 'Windows' : null
  const [choosing, setChoosing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  async function download(system) {
    setBusy(true)
    setMessage('')
    try {
      const response = await fetch('https://api.github.com/repos/dima-in/Oil/releases/latest')
      if (response.status === 404) {
        setMessage('Первый установщик ещё не опубликован. Попробуйте позже.')
        return
      }
      if (!response.ok) throw new Error()
      const release = await response.json()
      const asset = release.assets.find(item => item.name === files[system])
      if (asset) window.location.assign(asset.browser_download_url)
      else setMessage('Установщик для этой системы ещё не опубликован.')
    } catch {
      setMessage('Не удалось проверить обновление. Проверьте соединение и повторите.')
    } finally {
      setBusy(false)
    }
  }

  return <div>
    <button type="button" className="link-button" disabled={busy}
      onClick={() => preferred ? download(preferred) : setChoosing(!choosing)}>
      {busy ? 'Проверяем…' : 'Скачать приложение'}
    </button>
    {choosing && Object.keys(files).map(system => <button key={system} type="button"
      className="link-button" disabled={busy} onClick={() => download(system)}>{system}</button>)}
    {message && <p role="status">{message}</p>}
  </div>
}

import { useEffect, useState } from 'react'

const files = { Android: 'OilPress.apk', Windows: 'OilPress-setup.exe' }
const latestUrl = 'https://api.github.com/repos/dima-in/Oil/releases/latest'
const native = '__TAURI_INTERNALS__' in window
function getInstalledBuild() {
  if (!native) return 0
  const build = new URLSearchParams(location.search).get('clientBuild')
  try {
    if (/^[1-9]\d*$/.test(build)) sessionStorage.setItem('oil-client-build', build)
    return Number(build || sessionStorage.getItem('oil-client-build')) || 0
  } catch {
    return Number(build) || 0
  }
}
const installedBuild = getInstalledBuild()

export default function DownloadApp() {
  const platform = navigator.userAgentData?.platform || navigator.userAgent
  const preferred = /android/i.test(platform) ? 'Android' : /windows/i.test(platform) ? 'Windows' : null
  const [choosing, setChoosing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [updateUrl, setUpdateUrl] = useState('')

  useEffect(() => {
    if (!installedBuild || !preferred) return
    const controller = new AbortController()
    async function check() {
      try {
        const response = await fetch(latestUrl, { signal: controller.signal })
        if (!response.ok) return
        const release = await response.json()
        const build = /^crm-app-(\d+)$/.exec(release.tag_name)?.[1]
        const asset = release.assets.find(item => item.name === files[preferred])
        setUpdateUrl(Number(build) > installedBuild && asset ? asset.browser_download_url : '')
      } catch { /* Retry when the app next comes to the foreground. */ }
    }
    check()
    window.addEventListener('focus', check)
    return () => {
      controller.abort()
      window.removeEventListener('focus', check)
    }
  }, [preferred])

  async function download(system) {
    setBusy(true)
    setMessage('')
    try {
      const response = await fetch(latestUrl)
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

  if (installedBuild) return updateUrl
    ? <a className="link-button" href={updateUrl}>Обновить приложение</a>
    : null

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

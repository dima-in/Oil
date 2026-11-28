self.addEventListener('fetch', event => {
  if (event.request.mode !== 'navigate' || event.request.method !== 'GET') return
  event.respondWith(fetch(event.request).catch(() => new Response(
    '<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Выжимальня</title><main style="padding:2rem;font:18px sans-serif"><h1>Нет соединения</h1><p>Для работы с заказами подключитесь к интернету.</p><a href="/quick-order">Попробовать снова</a></main></html>',
    { headers: { 'Content-Type': 'text/html; charset=utf-8' }, status: 503 }
  )))
})

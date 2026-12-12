export async function request(path, { token, method = 'GET', data, signal } = {}) {
  const headers = {}
  if (token) headers.Authorization = `Bearer ${token}`
  if (data !== undefined) headers['Content-Type'] = 'application/json'

  const response = await fetch(`/api${path}`, {
    method, headers, signal, body: data === undefined ? undefined : JSON.stringify(data),
  })
  if (response.status === 204) return
  const body = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = body?.detail
    const message = Array.isArray(detail)
      ? detail.map(({ loc, msg }) => `${loc.at(-1)}: ${msg}`).join(' ')
      : detail
    const error = new Error(message || 'Could not complete the request. Try again.')
    error.status = response.status
    throw error
  }
  return body
}

export const money = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })
export const eventTime = new Intl.DateTimeFormat('en-IN', {
  dateStyle: 'medium', timeStyle: 'short',
})

export function localDateInput(iso) {
  const date = new Date(iso)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)
}

export function formValues(event) {
  event.preventDefault()
  return Object.fromEntries(new FormData(event.currentTarget))
}

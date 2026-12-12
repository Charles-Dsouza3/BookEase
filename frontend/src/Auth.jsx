import { useState } from 'react'
import { formValues, request } from './api'

export default function Auth({ onLogin }) {
  const [mode, setMode] = useState('login')
  const [pending, setPending] = useState(false)
  const [message, setMessage] = useState('')
  const registering = mode !== 'login'
  const organizing = mode === 'organizer'
  const title = organizing ? 'Create organizer account' : registering ? 'Create account' : 'Sign in'

  function changeMode(nextMode) {
    setMode(nextMode)
    setMessage('')
  }

  async function submit(event) {
    const data = formValues(event)
    setPending(true)
    setMessage('')
    try {
      if (registering) {
        await request(organizing ? '/auth/register-organizer' : '/auth/register', { method: 'POST', data })
      }
      const session = await request('/auth/login', {
        method: 'POST', data: { email: data.email, password: data.password },
      })
      onLogin(session)
    } catch (error) {
      setMessage(error.message)
    } finally {
      setPending(false)
    }
  }

  return (
    <section className="auth-grid">
      <div>
        <h1>Make a night<br />of it<span className="accent">.</span></h1>
        <p className="intro">Browse upcoming events, reserve tickets and manage your bookings.</p>
      </div>
      <form onSubmit={submit} className="panel grid gap-4">
        <h2>{title}</h2>
        {organizing && <label>Organization name <input name="organization_name" autoComplete="organization"
          required maxLength="100" /></label>}
        <label>Email <input name="email" type="email" autoComplete="email" required /></label>
        <label>Password <input name="password" type="password" required maxLength="128"
          minLength={registering ? 8 : 1} autoComplete={registering ? 'new-password' : 'current-password'} />
        </label>
        {message && <p role="alert" className="error">{message}</p>}
        <button className="primary" disabled={pending}>{pending ? 'Please wait…' : title}</button>
        <button type="button" className="text-button" disabled={pending}
          onClick={() => changeMode(registering ? 'login' : 'customer')}>
          {registering ? 'Already registered? Sign in' : 'New here? Create an account'}
        </button>
        {!registering && <button type="button" className="text-button" disabled={pending}
          onClick={() => changeMode('organizer')}>Host events with your organization</button>}
      </form>
    </section>
  )
}

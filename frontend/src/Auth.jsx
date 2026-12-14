import { useRef, useState } from 'react'
import './auth.css'
import { formValues, request } from './api'

export default function Auth({ onLogin }) {
  const [mode, setMode] = useState('login')
  const [pending, setPending] = useState(false)
  const [message, setMessage] = useState('')
  const [mismatch, setMismatch] = useState(false)
  const [switched, setSwitched] = useState(false)
  const [email, setEmail] = useState('')
  const confirmation = useRef(null)
  const registering = mode !== 'login'
  const organizing = mode === 'organizer'
  const title = organizing ? 'Create organizer account' : registering ? 'Create account' : 'Sign in'

  function changeMode(nextMode) {
    setSwitched(true)
    setMismatch(false)
    setMode(nextMode)
    setMessage('')
  }

  async function submit(event) {
    const { confirm_password, ...data } = formValues(event)
    if (registering && confirm_password !== data.password) {
      setMessage('')
      setMismatch(true)
      confirmation.current.focus()
      return
    }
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
    <section className={`auth-stage ${registering ? 'is-registering' : ''} ${switched ? 'has-switched' : ''}`}>
      {[false, true].map(right => (
        <div key={String(right)} aria-hidden={right !== registering}
          className={`auth-poster ${right ? 'poster-right' : 'poster-left'}`}>
          <h1>Make a night<br />of it<span className="accent">.</span></h1>
          <svg className="auth-wave" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            <path d="M 72 0 C 87 14 103 28 94 49 C 87 67 76 79 84 100 H 102 V 0 Z" />
          </svg>
        </div>
      ))}
      <form key={`form-${mode}`} onSubmit={submit} className="auth-form" aria-label={title}
        onChange={() => { setMismatch(false); setMessage('') }}>
        <h2>{title}</h2>
        {organizing && <label>Organization name <input name="organization_name" autoComplete="organization"
          required maxLength="100" /></label>}
        <label>Email <input name="email" type="email" autoComplete="email" required
          value={email} onChange={event => setEmail(event.target.value)} /></label>
        <label>Password <input name="password" type="password" required maxLength="128"
          placeholder={registering ? "At least 8 characters" : undefined}
          minLength={registering ? 8 : 1} autoComplete={registering ? 'new-password' : 'current-password'} />
        </label>
        {registering && <label>Confirm password
          <input ref={confirmation} name="confirm_password" type="password" autoComplete="new-password"
            required maxLength="128" aria-invalid={mismatch} aria-describedby={mismatch ? 'password-error' : undefined} />
        </label>}
        {mismatch && <p id="password-error" role="alert" className="error">Passwords do not match. Enter the same password twice.</p>}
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

import { useEffect, useRef, useState } from 'react'
import { money, request } from './api'

const weekday = new Intl.DateTimeFormat('en-IN', { weekday: 'short' })
const dateLabel = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
const clock = new Intl.DateTimeFormat('en-IN', { hour: 'numeric', minute: '2-digit' })

export default function ShowtimePicker({ event, token, onClose, onChoose, onExpired }) {
  const dialog = useRef(null)
  const [showtimes, setShowtimes] = useState(null)
  const [date, setDate] = useState('')
  const [selected, setSelected] = useState(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const element = dialog.current
    element.showModal()
    return () => element.close()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    request(`/events/${event.id}/showtimes`, { token, signal: controller.signal })
      .then(rows => { if (!controller.signal.aborted) setShowtimes(rows) })
      .catch(problem => {
        if (controller.signal.aborted) return
        if (problem.status === 401) onExpired('Your session has expired. Sign in again.')
        else setError(problem.message)
      })
    return () => controller.abort()
  }, [attempt, event.id, onExpired, token])

  const days = new Map()
  for (const showtime of showtimes ?? []) {
    const label = dateLabel.format(new Date(showtime.starts_at))
    if (!days.has(label)) days.set(label, [])
    days.get(label).push(showtime)
  }
  const activeDate = date || [...days.keys()][0]
  const slots = days.get(activeDate) ?? []
  const chosen = slots.find(showtime => showtime.id === selected && showtime.seats_available > 0)

  return (
    <dialog className="seat-dialog schedule-dialog" ref={dialog} aria-labelledby="schedule-title"
      onCancel={action => { action.preventDefault(); onClose() }}>
      <div className="seat-content">
        <button type="button" className="seat-close" onClick={onClose} aria-label="Close showtime selector">×</button>
        <h2 id="schedule-title">{event.name}</h2>
        <p className="muted">{event.venue}</p>
        {error ? <div className="schedule-block"><p role="alert" className="error">{error}</p>
          <button className="secondary" onClick={() => { setError(''); setAttempt(value => value + 1) }}>Try again</button>
        </div> : !showtimes ? <p className="schedule-block" role="status">Loading dates and times…</p>
          : days.size === 0 ? <p className="schedule-block">No upcoming showings.</p>
            : <>
              <section className="schedule-block" aria-labelledby="schedule-date">
                <h3 id="schedule-date">Choose a date</h3>
                <div className="date-options">
                  {[...days].map(([label, dates]) => <button key={label} className="secondary date-choice"
                    aria-pressed={activeDate === label} onClick={() => { setDate(label); setSelected(null) }}>
                    <span>{weekday.format(new Date(dates[0].starts_at))}</span>
                    <strong>{label}</strong>
                  </button>)}
                </div>
              </section>
              <section className="schedule-block" aria-labelledby="schedule-time">
                <h3 id="schedule-time">Choose a time</h3>
                <div className="time-options">
                  {slots.map(slot => <button key={slot.id} className="secondary time-choice"
                    aria-pressed={selected === slot.id} disabled={!slot.seats_available} onClick={() => setSelected(slot.id)}>
                    <strong>{clock.format(new Date(slot.starts_at))}</strong>
                    <span>{slot.seats_available ? `${money.format(slot.ticket_price)} per seat` : 'Sold out'}</span>
                  </button>)}
                </div>
              </section>
            </>}
      </div>
      <footer className="seat-footer">
        <div>{chosen ? `${activeDate} · ${clock.format(new Date(chosen.starts_at))}` : 'Select a date and time'}</div>
        <button className="primary" disabled={!chosen} onClick={() => onChoose(chosen)}>Continue to seats</button>
      </footer>
    </dialog>
  )
}

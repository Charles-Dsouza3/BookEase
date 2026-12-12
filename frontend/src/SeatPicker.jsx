import { useEffect, useRef, useState } from 'react'
import { eventTime, money, request } from './api'

const sectionName = index => ['Floor', 'Balcony', 'Gallery'][index] ?? `Upper section ${index - 2}`

function adjacentSeats(seats, count, movie) {
  for (let index = 0; index + count <= seats.length; index += 1) {
    const block = seats.slice(index, index + count)
    const row = block[0].code.split('-')[0]
    if (movie) {
      const first = Number(block[0].code.split('-')[1])
      const last = Number(block.at(-1).code.split('-')[1])
      if ([3, 7].some(aisle => first <= aisle && last > aisle) && block.every(seat => seat.code.startsWith(`${row}-`))) continue
    }
    if (block.every(seat => seat.available && seat.code.startsWith(`${row}-`))) {
      return block.map(seat => seat.code)
    }
  }
  return []
}

export default function SeatPicker({ event, token, onClose, onBack, onBooked, onExpired }) {
  const dialog = useRef(null)
  const [section, setSection] = useState(0)
  const [layout, setLayout] = useState(null)
  const [selected, setSelected] = useState([])
  const [groupSize, setGroupSize] = useState(2)
  const [loading, setLoading] = useState(true)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  const [hold, setHold] = useState(null)
  const [remaining, setRemaining] = useState(0)
  const visibleSeats = layout?.section === section ? layout.seats : []
  const movie = ['movie', 'movies', 'film', 'cinema'].includes(event.category.trim().toLowerCase())

  useEffect(() => {
    const element = dialog.current
    element.showModal()
    return () => element.close()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    request(`/events/${event.id}/seats?section=${section}`, { token, signal: controller.signal })
      .then(result => {
        if (controller.signal.aborted) return
        setLayout({ ...result, section })
        const unavailable = new Set(result.seats.filter(seat => !seat.available).map(seat => seat.code))
        setSelected(current => current.filter(code => !unavailable.has(code)))
      })
      .catch(problem => {
        if (controller.signal.aborted) return
        if (problem.status === 401) onExpired('Your session has expired. Sign in again.')
        else setError(problem.message)
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [event.id, token, section, revision, onExpired])

  useEffect(() => {
    if (!hold) return
    const timer = window.setInterval(() => {
      setRemaining(Math.max(0, Math.ceil((hold.deadline - performance.now()) / 1000)))
    }, 250)
    return () => window.clearInterval(timer)
  }, [hold])

  function refresh(nextSection = section) {
    setLoading(true)
    setSection(nextSection)
    setRevision(value => value + 1)
    setError('')
  }

  function toggleSeat(code) {
    setError('')
    setSelected(current => current.includes(code) ? current.filter(seat => seat !== code) : [...current, code])
  }

  function findTogether() {
    const block = adjacentSeats(visibleSeats, groupSize, movie)
    if (block.length) {
      setSelected(block)
      setError('')
    } else {
      setError('No seats together in this section. Try a smaller group or another section.')
    }
  }

  async function checkout() {
    setPending(true)
    setError('')
    try {
      if (hold) {
        onBooked(await request(`/events/${event.id}/holds/${hold.key}/confirm`, { token, method: 'POST' }))
      } else {
        const started = performance.now()
        const result = await request(`/events/${event.id}/holds`, {
          token, method: 'POST', data: { seats: selected },
        })
        const duration = Date.parse(result.expires_at) - Date.parse(result.server_time)
        const deadline = started + duration
        setRemaining(Math.max(0, Math.ceil((deadline - performance.now()) / 1000)))
        setHold({ ...result, deadline })
      }
    } catch (problem) {
      if (problem.status === 401) {
        onExpired('Your session has expired. Sign in again.')
      } else {
        if (problem.status === 409 || problem.status === 404) {
          setHold(null)
          setSelected([])
          refresh()
        }
        setError(problem.message)
      }
    } finally {
      setPending(false)
    }
  }

  async function leaveCheckout(exit) {
    if (hold) {
      setPending(true)
      try {
        await request(`/events/${event.id}/holds/${hold.key}`, { token, method: 'DELETE' })
      } catch (problem) {
        if (!exit && remaining > 0 && problem.status !== 404) {
          setError(problem.message)
          return
        }
      } finally {
        setPending(false)
      }
      setHold(null)
      refresh()
    }
    if (exit) exit()
  }

  const price = layout?.price ?? event.ticket_price
  function renderSeat(seat, numberOnly = false) {
    const picked = selected.includes(seat.code)
    return <button key={seat.code} type="button"
      className={`seat ${seat.available ? 'available' : seat.held ? 'held-seat' : 'booked-seat'} ${picked ? 'selected-seat' : ''}`}
      aria-label={`Seat ${seat.code}${seat.available ? '' : seat.reserved ? ', reserved' : seat.held ? ', on hold' : ', unavailable'}`}
      aria-pressed={picked} disabled={!seat.available || pending || (!picked && selected.length >= 8)}
      onClick={() => toggleSeat(seat.code)}>{numberOnly ? Number(seat.code.split('-')[1]) : seat.code}</button>
  }

  const movieRows = []
  if (movie) {
    for (let start = 0; start < visibleSeats.length; start += 10) movieRows.push(visibleSeats.slice(start, start + 10))
  }
  return (
    <dialog ref={dialog} className={`seat-dialog ${movie ? 'cinema-dialog' : ''}`} aria-labelledby="seat-title" onCancel={action => {
      action.preventDefault()
      if (!pending) leaveCheckout(onClose)
    }}>
      <div className="seat-content">
        <button className="seat-close" aria-label="Close seat selector" disabled={pending} onClick={() => leaveCheckout(onClose)}>×</button>
        <h2 id="seat-title">{hold ? 'Review your booking' : 'Pick your seats'}</h2>
        <p className="muted">{event.name} · {money.format(price)} per seat</p>
        <div className="showtime-strip"><span>{eventTime.format(new Date(event.starts_at))}</span>
          <button className="text-button" disabled={pending} onClick={() => leaveCheckout(onBack)}>Change showtime</button>
        </div>
        {hold ? <div className="checkout-review">
          <div className="hold-indicator">
            <span>{remaining ? 'Seats held for you' : 'Your seat hold expired'}</span>
            <strong role="timer" aria-label="Time remaining">{Math.floor(remaining / 60)}:{String(remaining % 60).padStart(2, '0')}</strong>
          </div>
          <dl>
            <div><dt>Venue</dt><dd>{event.venue}</dd></div>
            <div><dt>Seats</dt><dd>{hold.seats.join(' · ')}</dd></div>
          </dl>
          <button className="secondary" disabled={pending} onClick={() => leaveCheckout()}>{remaining ? 'Change seats' : 'Pick seats again'}</button>
        </div> : <>
        {!movie && <div className="seat-stage">{event.category.toLowerCase() === 'sports' ? 'FIELD' : 'STAGE'}</div>}
        <div className="seat-legend">
          <span><i className="seat-sample" /> Available</span>
          <span><i className="seat-sample selected-seat" /> Selected</span>
          <span><i className="seat-sample held-seat" /> On hold</span>
          <span><i className="seat-sample booked-seat" /> Reserved / unavailable</span>
        </div>
        {layout?.sections > 1 && <nav className="section-nav" aria-label="Seating sections">
          <button className="secondary" disabled={!section || pending || loading} onClick={() => refresh(section - 1)}>Previous</button>
          <span>{movie ? 'Auditorium' : sectionName(section)} · {section + 1} of {layout.sections}</span>
          <button className="secondary" disabled={section + 1 >= layout.sections || pending || loading} onClick={() => refresh(section + 1)}>Next</button>
        </nav>}
        <div className="seat-map" aria-busy={loading}>
          {loading ? <p role="status">Loading seat availability…</p> : layout && (
            <section className="seat-zone" aria-label={movie ? 'Cinema auditorium' : sectionName(section)}>
              <h3>{movie ? 'Auditorium' : sectionName(section)}</h3>
              {movie && visibleSeats.length > 0 ? <>
                <div className="cinema-rows">
                  {movieRows.map(row => <div className="cinema-row" key={row[0].code}>
                    <span className="row-letter">{row[0].code.split('-')[0]}</span>
                    {row.map(seat => renderSeat(seat, true))}
                  </div>)}
                </div>
                <div className="cinema-screen"><span>Screen</span></div>
              </> : visibleSeats.length ? <div className="seat-grid">{visibleSeats.map(seat => renderSeat(seat))}</div>
                : <p>No seats in this section.</p>}
            </section>
          )}
        </div>
        <div className="seat-tools">
          <label>Group size <select value={groupSize} onChange={e => setGroupSize(Number(e.target.value))}>
            {[2, 3, 4, 5, 6, 7, 8].map(size => <option key={size}>{size}</option>)}
          </select></label>
          <button className="secondary" disabled={loading || pending || !visibleSeats.length} onClick={findTogether}>Find seats together</button>
          <button className="text-button" disabled={loading || pending} onClick={() => refresh()}>Refresh</button>
        </div>
        <p className="seat-selection" aria-live="polite">{selected.length ? selected.join(' · ') : 'Select up to 8 seats.'}</p>
        </>}
        {error && <p role="alert" className="error seat-error">{error}</p>}
      </div>
      <footer className="seat-footer">
        <div><span>{selected.length} {selected.length === 1 ? 'seat' : 'seats'}</span><strong>{money.format(hold?.total ?? selected.length * price)}</strong></div>
        <button className="primary" disabled={!selected.length || pending || loading || (hold && remaining === 0)} onClick={checkout}>
          {pending ? 'Working…' : hold ? 'Confirm booking' : 'Review booking'}
        </button>
      </footer>
    </dialog>
  )
}

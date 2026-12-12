import { createRoot } from 'react-dom/client'
import { useEffect, useState } from 'react'
import Admin from './Admin'
import Auth from './Auth'
import { Bookings, EventCard, EventFilters } from './Events'
import SeatPicker from './SeatPicker'
import ShowtimePicker from './ShowtimePicker'
import { request } from './api'
import './styles.css'

function savedSession() {
  try {
    return JSON.parse(sessionStorage.getItem('house-lights-session'))
  } catch {
    return null
  }
}

function MemberArea({ session, onLogout }) {
  const [page, setPage] = useState('events')
  const [search, setSearch] = useState('')
  const [rows, setRows] = useState([])
  const [revision, setRevision] = useState(0)
  const [loading, setLoading] = useState(true)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [eventToBook, setEventToBook] = useState(null)
  const [showtime, setShowtime] = useState(null)
  const [saved, setSaved] = useState(null)
  const [saving, setSaving] = useState(null)
  const [category, setCategory] = useState('')
  const [sort, setSort] = useState('soonest')
  const [now, setNow] = useState(Date.now)
  const token = session.access_token
  const organizer = session.role === 'organizer'
  const path = page === 'bookings' ? '/bookings/me'
    : page === 'admin' ? '/events?include_past=true'
    : page === 'saved' ? '/events/saved?grouped=true'
    : search ? `/events/search?grouped=true&${search}` : '/events?grouped=true'

  useEffect(() => {
    const controller = new AbortController()
    request('/events/saved?grouped=true', { token, signal: controller.signal })
      .then(events => { if (!controller.signal.aborted) setSaved(new Set(events.map(event => event.id))) })
      .catch(problem => { if (!controller.signal.aborted) setError(problem.message) })
    return () => controller.abort()
  }, [token])

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    request(path, { token, signal: controller.signal }).then(data => {
      if (!controller.signal.aborted) setRows(data)
    }).catch(problem => {
      if (controller.signal.aborted) return
      if (problem.status === 401) onLogout('Your session has expired. Sign in again.')
      else setError(problem.message)
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false)
    })
    return () => controller.abort()
  }, [path, token, revision, onLogout])

  function navigate(nextPage) {
    if (nextPage === page) return
    setPage(nextPage)
    setSearch('')
    setCategory('')
    setRows([])
    setLoading(true)
    setError('')
    setNotice('')
  }

  async function toggleSaved(event) {
    const removing = saved.has(event.id)
    setSaving(event.id)
    setError('')
    try {
      await request(`/events/${event.id}/saved`, { token, method: removing ? 'DELETE' : 'PUT' })
      setSaved(current => {
        const updated = new Set(current)
        if (removing) updated.delete(event.id)
        else updated.add(event.id)
        return updated
      })
      if (removing && page === 'saved') setRows(current => current.filter(row => row.id !== event.id))
    } catch (problem) {
      if (problem.status === 401) onLogout('Your session has expired. Sign in again.')
      else setError(problem.message)
    } finally {
      setSaving(null)
    }
  }

  const browsing = page === 'events' || page === 'saved'
  const categories = browsing ? [...new Set(rows.map(event => event.category))].sort() : []
  const displayed = browsing ? rows.filter(event => !category || event.category === category) : []
  if (sort === 'price') displayed.sort((a, b) => a.ticket_price - b.ticket_price)
  if (sort === 'availability') displayed.sort((a, b) => b.seats_available - a.seats_available)

  function searchEvents(query) {
    setSearch(query)
    setRows([])
    setLoading(true)
    setNotice('')
    setError('')
    setRevision(value => value + 1)
  }

  function finishBooking(booking) {
    navigate('bookings')
    setEventToBook(null)
    setShowtime(null)
    setNotice(`Booking confirmed for ${booking.event_name}. Seats ${booking.seats.join(', ')}.`)
  }

  async function perform(url, options, successMessage) {
    setPending(true)
    setError('')
    setNotice('')
    try {
      await request(url, { ...options, token })
      setNotice(successMessage)
      setRevision(value => value + 1)
      return true
    } catch (problem) {
      if (problem.status === 401) onLogout('Your session has expired. Sign in again.')
      else setError(problem.message)
      if (problem.status === 409 || problem.status === 404) setRevision(value => value + 1)
      return false
    } finally {
      setPending(false)
    }
  }

  return (
    <>
      <header className="topbar">
        <div className="page-width topbar-inner">
          <span className="brand">House Lights<span className="accent">.</span></span>
          <nav aria-label="Main navigation">
            <button aria-current={page === 'events' ? 'page' : undefined} disabled={pending || saving !== null} onClick={() => navigate('events')}>Events</button>
            <button aria-current={page === 'saved' ? 'page' : undefined} disabled={pending || saving !== null} onClick={() => navigate('saved')}>Saved</button>
            <button aria-current={page === 'bookings' ? 'page' : undefined} disabled={pending} onClick={() => navigate('bookings')}>My bookings</button>
            {(session.role === 'admin' || organizer) && <button aria-current={page === 'admin' ? 'page' : undefined}
              disabled={pending} onClick={() => navigate('admin')}>{organizer ? 'Organizer' : 'Admin'}</button>}
          </nav>
          <button className="secondary sign-out" onClick={() => onLogout()}>Sign out</button>
        </div>
      </header>
      <main className="page-width">
        <section className={page === 'events' ? 'page-intro discovery-hero' : 'page-intro'}>
          <h1>{{ events: 'Find your next night out', saved: 'Saved events', bookings: 'My bookings', admin: organizer ? 'Organizer dashboard' : 'Event admin' }[page]}<span className="accent">.</span></h1>
          {page === 'events' && <p className="intro">Discover live events and pick your spot in the venue.</p>}
        </section>
        {page === 'events' && <EventFilters key={page} onSearch={searchEvents} />}
        {error && <p role="alert" className="feedback error">{error}</p>}
        {notice && <p role="status" className="feedback success">{notice}</p>}
        {loading && <p role="status" className="mt-5 muted">Loading…</p>}
        {browsing && !loading && (
          <>
            <div className="list-heading"><h2>{page === 'saved' ? 'Your shortlist' : search ? 'Your search' : 'Coming up'}</h2><span>{displayed.length} {displayed.length === 1 ? 'event' : 'events'}</span></div>
            {rows.length > 0 && <div className="browse-controls">
              <div className="category-rail" aria-label="Filter by event type">
                {['', ...categories].map(type => <button key={type} className="secondary"
                  aria-pressed={category === type} onClick={() => setCategory(type)}>{type || 'All events'}</button>)}
              </div>
              <label>Sort by <select value={sort} onChange={e => setSort(e.target.value)}>
                <option value="soonest">Soonest</option><option value="price">Lowest price</option>
                <option value="availability">Most availability</option>
              </select></label>
            </div>}
            {displayed.length ? <div className="event-grid">
              {displayed.map(event => <EventCard key={event.id} event={event} now={now} pending={pending}
                saved={saved?.has(event.id) ?? false} saving={saving !== null || saved === null}
                onSave={toggleSaved} onChoose={setEventToBook} />)}
            </div> : <p className="panel">{page === 'saved' ? 'Save an upcoming event to see it here.' : 'No events found.'}</p>}
          </>
        )}
        {page === 'bookings' && !loading && <Bookings bookings={rows} pending={pending} now={now}
          onCancel={id => perform(`/bookings/${id}/cancel`, { method: 'POST' }, 'Booking cancelled.')} />}
        {page === 'admin' && !loading && <Admin events={rows} pending={pending} perform={perform} />}
      </main>
      {eventToBook && (showtime
        ? <SeatPicker event={showtime} token={token} onClose={() => { setShowtime(null); setEventToBook(null) }}
          onBack={() => setShowtime(null)} onBooked={finishBooking} onExpired={onLogout} />
        : <ShowtimePicker event={eventToBook} token={token} onClose={() => setEventToBook(null)}
          onChoose={setShowtime} onExpired={onLogout} />)}
    </>
  )
}

function App() {
  const [session, setSession] = useState(savedSession)
  const [message, setMessage] = useState('')
  const [logout] = useState(() => (reason = '') => {
    sessionStorage.removeItem('house-lights-session')
    setSession(null)
    setMessage(reason)
  })

  if (session) return <MemberArea session={session} onLogout={logout} />

  return (
    <>
      <header className="topbar"><div className="page-width topbar-inner">
        <span className="brand">House Lights<span className="accent">.</span></span>
      </div></header>
      <main className="page-width">
        {message && <p role="status" className="feedback">{message}</p>}
        <Auth onLogin={data => {
          sessionStorage.setItem('house-lights-session', JSON.stringify(data))
          setSession(data)
          setMessage('')
        }} />
      </main>
    </>
  )
}

createRoot(document.getElementById('root')).render(<App />)

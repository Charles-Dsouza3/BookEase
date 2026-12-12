import { useState } from 'react'
import { eventTime, formValues, money } from './api'

export function EventFilters({ onSearch }) {
  const [showFilters, setShowFilters] = useState(false)
  return (
    <>
    <button type="button" className="secondary filter-toggle" aria-expanded={showFilters}
      aria-controls="event-filters" onClick={() => setShowFilters(!showFilters)}>
      {showFilters ? 'Hide filters' : 'Search and filter events'}
    </button>
    <form id="event-filters" className={`panel filters event-filters ${showFilters ? 'filters-open' : ''}`} onSubmit={event => {
      const values = formValues(event)
      for (const key of ['date_from', 'date_to']) {
        if (values[key]) values[key] = new Date(values[key]).toISOString()
      }
      onSearch(new URLSearchParams(Object.entries(values).filter(([, value]) => value.trim())).toString())
      setShowFilters(false)
    }} onReset={() => {
      onSearch('')
      setShowFilters(false)
    }}>
      <label>Event name <input name="name" placeholder="e.g. jazz" maxLength="100" /></label>
      <label>Venue <input name="venue" placeholder="e.g. City Hall" maxLength="100" /></label>
      <label>Category <input name="category" placeholder="e.g. Concert" maxLength="100" /></label>
      <label>From <input name="date_from" type="datetime-local" /></label>
      <label>To <input name="date_to" type="datetime-local" /></label>
      <label>Min price (₹) <input name="min_price" type="number" min="0" max="1000000" step="0.01" /></label>
      <label>Max price (₹) <input name="max_price" type="number" min="0" max="1000000" step="0.01" /></label>
      <div className="flex gap-2 self-end">
        <button className="primary grow">Search</button>
        <button type="reset" className="secondary">Reset</button>
      </div>
    </form>
    </>
  )
}

function eventState(event, now) {
  if (Date.parse(event.starts_at) <= now) return 'Started'
  return event.seats_available === 0 ? 'Sold out' : null
}

export function EventCard({ event, pending, onChoose, now, saved, saving, onSave }) {
  const unavailable = eventState(event, now)
  const category = event.category.toLowerCase()
  const theme = ['movie', 'movies', 'film', 'cinema'].includes(category.trim()) ? 'movie'
    : ['concert', 'conference', 'sports', 'theatre'].includes(category) ? category : 'other'
  const artwork = event.banner_image_url || (theme === 'concert' ? '/images/jazz-club.png' : null)

  return (
    <article className={`event-card ${theme}`}>
      <div className="event-artwork">
        <div className="artwork-placeholder" aria-hidden="true"><span>{event.category}</span><span className="artwork-orbit" /></div>
        {artwork && <img src={artwork} alt="" loading="lazy"
          onError={action => { action.currentTarget.dataset.failed = 'true' }} />}
        <div className="event-band">
          <span>{event.category}</span>
          <span>{event.code}</span>
        </div>
      </div>
      <div className="card-content">
        <h3>{event.name}</h3>
        <p className="text-sm mt-2">
          <time dateTime={event.starts_at}>{eventTime.format(new Date(event.starts_at))}</time>
          {event.showtime_count > 1 && ` · ${event.showtime_count} showings`}
        </p>
        <p className="muted text-sm break-words">{event.venue}</p>
        <div className="ticket-details">
          <strong>{event.showtime_count > 1 && <small>From </small>}{money.format(event.ticket_price)} <small>/ ticket</small></strong>
          <span className={event.seats_available < 6 && !unavailable ? 'seats-low' : ''}>
            {unavailable || `${event.seats_available} seats left`}
          </span>
        </div>
        <div className="flex gap-2 items-end">
          <button type="button" className="primary grow" disabled={Boolean(unavailable) || pending}
            onClick={() => onChoose(event)}>Choose date &amp; time</button>
          <button type="button" className="secondary save-event" aria-label={`Save ${event.name}`}
            aria-pressed={saved} disabled={saving} onClick={() => onSave(event)}>{saved ? '♥' : '♡'}</button>
        </div>
      </div>
    </article>
  )
}

function calendarLink(booking) {
  const escape = value => String(value).replace(/\\/g, '\\\\').replace(/\r?\n/g, '\\n').replace(/[;,]/g, '\\$&')
  const date = value => new Date(value).toISOString().replace(/[-:]/g, '').replace(/\.\d{3}/, '')
  const lines = [
    'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//House Lights//Bookings//EN', 'BEGIN:VEVENT',
    `UID:booking-${booking.id}@house-lights`, `DTSTAMP:${date(booking.booked_at)}`,
    `DTSTART:${date(booking.event_starts_at)}`, `SUMMARY:${escape(booking.event_name)}`,
    `LOCATION:${escape(booking.event_venue)}`, 'END:VEVENT', 'END:VCALENDAR',
  ]
  const url = URL.createObjectURL(new Blob([lines.join('\r\n') + '\r\n'], { type: 'text/calendar' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `house-lights-booking-${booking.id}.ics`
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function Bookings({ bookings, pending, now, onCancel }) {
  if (!bookings.length) return <p className="panel">You haven’t booked any tickets yet.</p>

  return (
    <div className="grid gap-3">
      {bookings.map(booking => {
        const canCancel = booking.status === 'confirmed' && Date.parse(booking.event_starts_at) > now
        return (
          <article key={booking.id} className="panel booking-row">
            <div>
              <h3>{booking.event_name}</h3>
              <p className="muted">{eventTime.format(new Date(booking.event_starts_at))} · {booking.event_venue}</p>
              {booking.event_deleted && <p className="muted">Event removed from listings</p>}
              <p className="text-sm mt-1">Booked {eventTime.format(new Date(booking.booked_at))}</p>
              <p className="muted text-sm">Booking reference HL-{booking.id}</p>
            </div>
            <div>
              <p><strong>{money.format(booking.total_price)}</strong> · {booking.tickets} {booking.tickets === 1 ? 'ticket' : 'tickets'}</p>
              <p className={`status ${booking.status}`}>{booking.status}</p>
              {booking.seats?.length > 0 && <p className="booking-seats">{booking.seats.join(" · ")}</p>}
            </div>
            {canCancel && <div className="booking-actions">
              <button className="secondary" onClick={() => calendarLink(booking)}>Add to calendar</button>
              <button className="secondary" disabled={pending} onClick={() => onCancel(booking.id)}>Cancel booking</button>
            </div>}
          </article>
        )
      })}
    </div>
  )
}

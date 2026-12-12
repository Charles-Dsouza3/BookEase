import { useState } from 'react'
import { eventTime, formValues, localDateInput } from './api'

function EventForm({ selected, pending, onSave, onClose }) {
  const [bannerUrl, setBannerUrl] = useState(selected?.banner_image_url || '')
  return (
    <form className="panel" onSubmit={event => {
      const values = formValues(event)
      values.starts_at = new Date(values.starts_at).toISOString()
      if (!selected) values.seats_available = Number(values.seats_available)
      onSave(selected?.id, values)
    }}>
      <h2>{selected ? 'Edit event' : 'Add an event'}</h2>
      <div className="filters mt-4">
        <label>Event code <input name="code" defaultValue={selected?.code} required maxLength="100" /></label>
        <label>Event name <input name="name" defaultValue={selected?.name} required maxLength="100" /></label>
        <label>Venue <input name="venue" defaultValue={selected?.venue} required maxLength="100" /></label>
        <label>Category <input name="category" defaultValue={selected?.category} required maxLength="100" /></label>
        <label>Start time <input name="starts_at" type="datetime-local" required
          defaultValue={selected ? localDateInput(selected.starts_at) : ''} /></label>
        <label>Ticket price (₹) <input name="ticket_price" type="number" min="0" max="1000000"
          step="0.01" defaultValue={selected?.ticket_price} required /></label>
        <label className="banner-url-field">Banner image URL <input name="banner_image_url" type="url"
          placeholder="https://example.com/event-banner.jpg" maxLength="2048"
          value={bannerUrl} onChange={event => setBannerUrl(event.target.value)} />
          <span className="muted text-sm">Paste a public image link. Leave blank to use the category artwork.</span>
        </label>
        {!selected && <label>Starting seats <input name="seats_available" type="number" min="0" max="1000000" required /></label>}
      </div>
      {bannerUrl && <div className="banner-preview">
        <span className="muted text-sm">Banner preview</span>
        <img src={bannerUrl} alt="Event banner preview" onError={event => { event.currentTarget.dataset.failed = 'true' }} />
      </div>}
      <div className="flex flex-wrap gap-2 mt-4">
        <button className="primary" disabled={pending}>{selected ? 'Save changes' : 'Create event'}</button>
        {selected && <button type="button" className="secondary" disabled={pending} onClick={onClose}>Close editor</button>}
      </div>
    </form>
  )
}

function ShowtimeForm({ item, editing, pending, onSave, onClose }) {
  return <form className="panel" onSubmit={async action => {
    const values = formValues(action)
    const data = { starts_at: new Date(values.starts_at).toISOString(), ticket_price: values.ticket_price }
    if (!editing) data.seats_available = Number(values.seats_available)
    await onSave(data)
  }}>
    <h2>{editing ? 'Edit showtime' : 'Add showtime'} · {item.name}</h2>
    <div className="filters mt-4">
      <label>Showtime <input name="starts_at" type="datetime-local" required
        defaultValue={editing ? localDateInput(item.starts_at) : ''} /></label>
      <label>Showtime price (₹) <input name="ticket_price" type="number" step="0.01" min="0" max="1000000"
        defaultValue={item.ticket_price} required /></label>
      {!editing && <label>Showtime capacity <input name="seats_available" type="number" min="0" max="1000000" required /></label>}
    </div>
    <div className="flex flex-wrap gap-2 mt-4">
      <button className="primary" disabled={pending}>{editing ? 'Save showtime' : 'Create showtime'}</button>
      <button type="button" className="secondary" disabled={pending} onClick={onClose}>Close schedule editor</button>
    </div>
  </form>
}

export default function Admin({ events, pending, perform }) {
  const [selected, setSelected] = useState(null)
  const [schedule, setSchedule] = useState(null)
  const [formVersion, setFormVersion] = useState(0)

  async function save(id, data) {
    if (await perform(id ? `/events/${id}` : '/events', {
      method: id ? 'PUT' : 'POST', data,
    }, id ? 'Event updated.' : 'Event added.')) {
      setSelected(null)
      setFormVersion(version => version + 1)
    }
  }

  async function remove(event) {
    const message = event.parent_id ? 'Remove this showing?' : `Remove “${event.name}” and all its showings from listings?`
    if (!window.confirm(message)) return
    if (await perform(`/events/${event.id}`, { method: 'DELETE' }, 'Event removed.') && selected?.id === event.id) {
      setSelected(null)
    }
  }

  async function saveShowtime(data) {
    const { item, editing } = schedule
    const path = editing ? `/events/${item.parent_id}/showtimes/${item.id}` : `/events/${item.id}/showtimes`
    if (await perform(path, { method: editing ? 'PUT' : 'POST', data }, 'Showtime saved.')) setSchedule(null)
  }

  return (
    <div className="grid gap-5">
      <EventForm key={selected?.id ?? `new-${formVersion}`} selected={selected}
        pending={pending} onSave={save} onClose={() => setSelected(null)} />
      {schedule && <ShowtimeForm key={`${schedule.item.id}-${schedule.editing}`} {...schedule}
        pending={pending} onSave={saveShowtime} onClose={() => setSchedule(null)} />}
      <h2>Manage events</h2>
      {!events.length && <p className="panel">There are no events to manage yet.</p>}
      {events.map(event => (
        <article key={event.id} className="panel admin-row">
          <div>
            {event.banner_image_url && <img className="admin-banner-thumb" src={event.banner_image_url} alt=""
              onError={action => { action.currentTarget.dataset.failed = 'true' }} />}
            <h3>{event.name}</h3>
            <p className="muted">{event.parent_id ? 'Additional showing' : event.code} · {eventTime.format(new Date(event.starts_at))} · {event.seats_available} seats left</p>
          </div>
          <div className="flex flex-wrap gap-2">
            {event.parent_id ? <button className="secondary" disabled={pending}
              onClick={() => setSchedule({ item: event, editing: true })}>Edit showtime</button>
              : <>
                <button className="secondary" disabled={pending} onClick={() => setSelected(event)}>Edit</button>
                <button className="secondary" disabled={pending} onClick={() => setSchedule({ item: event, editing: false })}>Add showtime</button>
              </>}
            <button className="secondary danger" disabled={pending} onClick={() => remove(event)}>Delete</button>
          </div>
          <form className="flex flex-wrap items-end gap-2" onSubmit={async form => {
            const element = form.currentTarget
            const { seats } = formValues(form)
            const success = await perform(`/events/${event.id}/add-seats`, {
              method: 'POST', data: { seats: Number(seats) },
            }, 'Seats added.')
            if (success) element.reset()
          }}>
            <label className="w-28">Seats to add <input name="seats" type="number" min="1" max="1000000" required /></label>
            <button className="secondary" disabled={pending}>Add seats</button>
          </form>
        </article>
      ))}
    </div>
  )
}

import { useEffect, useState } from 'react'
import './App.css'

const API = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:5000').replace(/\/$/, '')
const localDateString = date => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`

async function api(path, options = {}) {
  const response = await fetch(`${API}${path}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
  })
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(payload.error || `Request failed (${response.status})`)
  return payload
}

function AuthPanel({ onAuthenticated }) {
  const [mode, setMode] = useState('login')
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const user = await api(mode === 'login' ? '/api/users/login' : '/api/users', {
        method: 'POST',
        body: JSON.stringify(mode === 'login' ? { email, password } : { username, email, password }),
      })
      localStorage.setItem('splittrip_user', JSON.stringify(user))
      onAuthenticated(user)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="auth-card">
      <div className="auth-copy">
        <span className="eyebrow">YOUR TRAVEL COMPANION</span>
        <h1>Trips are better when everyone is on the same page.</h1>
        <p>Sign in to build optimized itineraries, organise your plans and keep trip expenses together.</p>
        <div className="auth-decoration">✦</div>
      </div>
      <form className="auth-form" onSubmit={submit}>
        <div className="auth-tabs">
          <button type="button" className={mode === 'login' ? 'selected' : ''} onClick={() => { setMode('login'); setError('') }}>Sign in</button>
          <button type="button" className={mode === 'register' ? 'selected' : ''} onClick={() => { setMode('register'); setError('') }}>Create account</button>
        </div>
        <h2>{mode === 'login' ? 'Welcome back' : 'Create your account'}</h2>
        {mode === 'register' && <label>Your name<input required value={username} onChange={e => setUsername(e.target.value)} placeholder="e.g. Sam" /></label>}
        <label>Email address<input required type="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="you@example.com" /></label>
        <label>Password<input required minLength={8} type="password" value={password} onChange={e => setPassword(e.target.value)} placeholder="At least 8 characters" /></label>
        {error && <p className="notice error">{error}</p>}
        <button className="primary-btn" disabled={busy}>{busy ? 'Please wait…' : mode === 'login' ? 'Sign in →' : 'Create account →'}</button>
        <p className="form-footnote">Your password is stored as a secure hash by the backend.</p>
      </form>
    </section>
  )
}

function TripGenerator({ user, onGenerated }) {
  const today = localDateString(new Date())
  const futureDate = new Date()
  futureDate.setDate(futureDate.getDate() + 14)
  const defaultDate = localDateString(futureDate)
  const [destination, setDestination] = useState('')
  const [startDate, setStartDate] = useState(defaultDate)
  const [days, setDays] = useState('4')
  const [budget, setBudget] = useState('')
  const [travellers, setTravellers] = useState('2')
  const [accommodation, setAccommodation] = useState('hotel')
  const [schedule, setSchedule] = useState('balanced')
  const [grouping, setGrouping] = useState('proximity')
  const [transport, setTransport] = useState('flexible')
  const [preferences, setPreferences] = useState('')
  const [dietary, setDietary] = useState('')
  const [showMore, setShowMore] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const endDate = new Date(`${startDate}T00:00:00`)
  endDate.setDate(endDate.getDate() + Number(days) - 1)
  const endDateText = endDate.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const result = await api('/api/ai/generate', {
        method: 'POST',
        body: JSON.stringify({
          destination: destination.trim(), start_date: startDate, days: Number(days),
          budget: budget || null, traveller_count: Number(travellers),
          accommodation_type: accommodation, schedule_type: schedule,
          grouping_preference: grouping, transport_preference: transport,
          preferences: preferences.trim(), dietary_preferences: dietary.trim(), created_by: user.id,
        }),
      })
      onGenerated(result)
      setDestination('')
      setBudget('')
      setPreferences('')
      setDietary('')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="generator" id="planner">
      <div className="generator-copy">
        <span className="eyebrow light">HYBRID AI + ALGORITHM PLANNER</span>
        <h1>Your next adventure starts here.</h1>
        <p>Tell us when you're going, who's coming and how you like to travel. AI discovers places; optimization algorithms build the schedule.</p>
        <div className="generator-points"><span>✦ Date-aware trip status</span><span>✦ Per-person budget planning</span><span>✦ Flexible schedule pace</span><span>✦ Nearby attractions grouped together</span></div>
      </div>
      <form className="trip-form" onSubmit={submit}>
        <div className="form-heading"><span>✈</span><div><h2>Plan a new trip</h2><p>Set your trip details. We'll handle the planning.</p></div></div>
        <label>Where do you want to go?<input required maxLength={120} value={destination} onChange={e => setDestination(e.target.value)} placeholder="e.g. Coorg, Karnataka" /></label>
        <div className="form-row">
          <label>Start date<input required type="date" min={today} value={startDate} onChange={e => setStartDate(e.target.value)} /></label>
          <label>Duration<select value={days} onChange={e => setDays(e.target.value)}>{[1,2,3,4,5,6,7,8,9,10,12,14].map(n => <option key={n} value={n}>{n} days</option>)}</select></label>
        </div>
        <p className="date-hint">Your trip ends on <strong>{endDateText}</strong></p>
        <div className="form-row">
          <label>People travelling<input required type="number" min="1" max="30" value={travellers} onChange={e => setTravellers(e.target.value)} /></label>
          <label>Budget per person (₹)<input type="number" min="1" step="1" value={budget} onChange={e => setBudget(e.target.value)} placeholder="Optional" /></label>
        </div>
        <div className="form-row">
          <label>Type of stay<select value={accommodation} onChange={e => setAccommodation(e.target.value)}><option value="hotel">Hotel</option><option value="hostel">Hostel</option><option value="resort">Resort</option><option value="homestay">Homestay</option><option value="vacation_rental">Vacation rental / Airbnb</option><option value="friends_family">Staying with friends / family</option><option value="undecided">Not decided yet</option></select></label>
          <label>Schedule pace<select value={schedule} onChange={e => setSchedule(e.target.value)}><option value="relaxed">Relaxed · more free time</option><option value="balanced">Balanced · a bit of everything</option><option value="packed">Packed · see as much as possible</option></select></label>
        </div>
        <label>How should we group places?<select value={grouping} onChange={e => setGrouping(e.target.value)}><option value="proximity">Nearby places together (recommended)</option><option value="interests">Group by type of activity</option><option value="balanced">Balanced mix of nearby places</option></select></label>
        <label>What kind of trip do you like?<textarea rows="2" value={preferences} onChange={e => setPreferences(e.target.value)} placeholder="Beaches, cafes, history, adventure…" /></label>
        <button type="button" className="advanced-toggle" onClick={() => setShowMore(value => !value)}>{showMore ? '− Hide extra preferences' : '+ More preferences'}</button>
        {showMore && <div className="advanced-fields">
          <label>Preferred transport<select value={transport} onChange={e => setTransport(e.target.value)}><option value="flexible">Flexible / decide later</option><option value="walking_public">Walking + public transport</option><option value="rental_two_wheeler">Rental two-wheeler</option><option value="rental_car">Rental car</option><option value="taxi">Taxi / cab</option><option value="private_vehicle">Own / private vehicle</option></select></label>
          <label>Dietary preferences (optional)<input value={dietary} onChange={e => setDietary(e.target.value)} placeholder="e.g. vegetarian, vegan, no seafood" /></label>
        </div>}
        {error && <p className="notice error">{error}</p>}
        <button className="primary-btn" disabled={busy}>{busy ? <><span className="spinner" /> Creating your itinerary…</> : 'Build my optimized itinerary ↗'}</button>
        <p className="form-footnote">Budget is per person and currently optimizes attraction/activity costs. Stay preferences are saved but accommodation is not booked or priced.</p>
      </form>
    </section>
  )
}

function TripDetails({ trip, onClose }) {
  const [items, setItems] = useState([])
  const [error, setError] = useState('')
  useEffect(() => {
    api(`/api/trips/${trip.id}/itinerary`).then(setItems).catch(err => setError(err.message))
  }, [trip.id])
  const days = [...new Set(items.map(item => item.day_number))].sort((a, b) => a - b)
  const start = trip.start_date ? new Date(`${trip.start_date}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : null
  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}>
      <section className="trip-modal" role="dialog" aria-modal="true" aria-label={`${trip.title} itinerary`}>
        <div className="modal-heading"><div><span className="eyebrow">YOUR ITINERARY</span><h2>{trip.title}</h2><p>{trip.description}</p></div><button className="close-btn" onClick={onClose} aria-label="Close">×</button></div>
        <div className="trip-meta-grid">
          {start && <span><small>START DATE</small><strong>{start}</strong></span>}
          {trip.traveller_count && <span><small>TRAVELLERS</small><strong>{trip.traveller_count} people</strong></span>}
          {trip.accommodation_type && <span><small>STAY</small><strong>{trip.accommodation_type.replaceAll('_', ' ')}</strong></span>}
          {trip.schedule_type && <span><small>PACE</small><strong>{trip.schedule_type}</strong></span>}
          {trip.status && <span><small>STATUS</small><strong className={trip.status === 'Upcoming' ? 'status-upcoming' : 'status-normal'}>{trip.status}</strong></span>}
        </div>
        {trip.planner_stats && <details className="planner-stats"><summary>Optimization report</summary>
          <span>{trip.planner_stats.selected_count} places selected from {trip.planner_stats.candidate_count} candidates</span>
          <span>Estimated attraction cost: ₹{Number(trip.planner_stats.estimated_attraction_cost_inr || 0).toLocaleString('en-IN')} per person</span>
          <small>Algorithms: {(trip.planner_stats.algorithms || []).join(' · ')}</small>
        </details>}
        {error && <p className="notice error">{error}</p>}
        {days.length === 0 && !error ? <p className="empty-state">Loading itinerary…</p> : days.map(day => (
          <div className="day-block" key={day}><h3>Day {day}</h3>{items.filter(item => item.day_number === day).map(item => <article className="activity" key={item.id}><time>{item.activity_time || 'Flexible'}</time><div><h4>{item.activity}</h4>{item.notes && <details className="activity-details"><summary>Activity details</summary><p>{item.notes}</p></details>}</div></article>)}</div>
        ))}
      </section>
    </div>
  )
}

function Dashboard({ user, onLogout }) {
  const [trips, setTrips] = useState([])
  const [selectedTrip, setSelectedTrip] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  async function loadTrips() {
    setLoading(true)
    setError('')
    try { setTrips(await api(`/api/trips?user_id=${user.id}`)) }
    catch (err) { setError(err.message) }
    finally { setLoading(false) }
  }
  useEffect(() => { loadTrips() }, [user.id])

  function generated(result) {
    const newTrip = { ...result, id: result.trip_id, description: result.summary, created_at: new Date().toISOString() }
    setTrips(current => [newTrip, ...current])
    setSelectedTrip(newTrip)
  }

  return (
    <div className="app-shell">
      <header className="navbar"><a className="brand" href="#top">Split<span>Trip.</span></a><nav><a className="active" href="#top">Dashboard</a><a href="#planner">Plan a Trip</a><a href="#my-trips">My Trips</a></nav><div className="user-area"><span className="avatar">{user.username?.[0]?.toUpperCase() || 'S'}</span><span className="user-name">{user.username}</span><button onClick={onLogout} className="logout-btn">Sign out</button></div></header>
      <main className="container" id="top">
        <div className="welcome"><div><span className="eyebrow">YOUR TRAVEL COMPANION</span><h2>Welcome back, {user.username}.</h2><p>Every good trip starts with a plan. Here's yours.</p></div><span className="welcome-sparkle">✦</span></div>
        <TripGenerator user={user} onGenerated={generated} />
        <section className="recent-trips" id="my-trips"><div className="section-heading"><div><span className="eyebrow">THE ADVENTURES</span><h2>Your trips</h2><p>All your saved travel plans, in one place.</p></div><button className="text-btn" onClick={loadTrips}>↻ Refresh</button></div>
          {error && <p className="notice error">{error}</p>}
          {loading ? <p className="empty-state">Loading your trips…</p> : trips.length === 0 ? <div className="empty-state"><span>🧭</span><h3>No trips yet</h3><p>Generate your first itinerary above. Your future self will appreciate the organisation.</p></div> : <div className="trip-grid">{trips.map((trip, index) => <button className="trip-card" key={trip.id} onClick={() => setSelectedTrip(trip)}><span className={`trip-art art-${index % 3}`}>{['✦','⌁','⌖'][index % 3]}</span><span className="trip-card-content"><span className="trip-card-top"><span className="trip-label">SAVED TRIP</span><span className={`trip-status ${trip.status === 'Upcoming' ? 'status-upcoming' : ''}`}>{trip.status || 'Planned'}</span></span><strong>{trip.title}</strong><span className="trip-description">{trip.start_date ? new Date(`${trip.start_date}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : 'Date not set'} · {trip.traveller_count || 1} traveller(s)</span><span className="trip-open">View itinerary ↗</span></span></button>)}</div>}
        </section>
      </main>
      <footer>SplitTrip © 2026 <span>·</span> Make memories, not spreadsheets.</footer>
      {selectedTrip && <TripDetails trip={selectedTrip} onClose={() => setSelectedTrip(null)} />}
    </div>
  )
}

export default function App() {
  const [user, setUser] = useState(() => {
    try { return JSON.parse(localStorage.getItem('splittrip_user') || 'null') }
    catch { return null }
  })
  function logout() {
    localStorage.removeItem('splittrip_user')
    setUser(null)
  }
  return user ? <Dashboard user={user} onLogout={logout} /> : <div className="auth-page"><AuthPanel onAuthenticated={setUser} /></div>
}

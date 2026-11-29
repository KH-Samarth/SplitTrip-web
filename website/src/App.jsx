import { useEffect, useState } from 'react'
import './App.css'

const API = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:5000').replace(/\/$/, '')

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
        <p>Sign in to create AI-assisted itineraries, organise your plans and keep trip expenses together.</p>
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
  const [destination, setDestination] = useState('')
  const [days, setDays] = useState('4')
  const [budget, setBudget] = useState('')
  const [preferences, setPreferences] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const result = await api('/api/ai/generate', {
        method: 'POST',
        body: JSON.stringify({
          destination: destination.trim(),
          days: Number(days),
          budget: budget || null,
          preferences: preferences.trim(),
          created_by: user.id,
        }),
      })
      onGenerated(result)
      setDestination('')
      setBudget('')
      setPreferences('')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="generator" id="planner">
      <div className="generator-copy">
        <span className="eyebrow light">AI-POWERED TRAVEL PLANNER</span>
        <h1>Your next adventure starts here.</h1>
        <p>Tell us where you want to go. SplitTrip will build a day-by-day plan you can save and organise.</p>
        <div className="generator-points"><span>✦ Day-wise itinerary</span><span>✦ Budget-aware suggestions</span><span>✦ Saved to My Trips</span></div>
      </div>
      <form className="trip-form" onSubmit={submit}>
        <div className="form-heading"><span>✈</span><div><h2>Plan a new trip</h2><p>A few details. A whole itinerary.</p></div></div>
        <label>Where do you want to go?<input required maxLength={120} value={destination} onChange={e => setDestination(e.target.value)} placeholder="e.g. Coorg, Karnataka" /></label>
        <div className="form-row">
          <label>Duration<select value={days} onChange={e => setDays(e.target.value)}>{[1,2,3,4,5,6,7,8,9,10,12,14].map(n => <option key={n} value={n}>{n} days</option>)}</select></label>
          <label>Budget per person (₹)<input type="number" min="1" step="1" value={budget} onChange={e => setBudget(e.target.value)} placeholder="Optional" /></label>
        </div>
        <label>What kind of trip do you like?<textarea rows="3" value={preferences} onChange={e => setPreferences(e.target.value)} placeholder="Nature, cafes, adventure, relaxed pace…" /></label>
        {error && <p className="notice error">{error}</p>}
        <button className="primary-btn" disabled={busy}>{busy ? <><span className="spinner" /> Creating your itinerary…</> : 'Generate my trip ↗'}</button>
        <p className="form-footnote">AI suggestions can be imperfect. Check local details before travelling.</p>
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
  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}>
      <section className="trip-modal" role="dialog" aria-modal="true" aria-label={`${trip.title} itinerary`}>
        <div className="modal-heading"><div><span className="eyebrow">YOUR ITINERARY</span><h2>{trip.title}</h2><p>{trip.description}</p></div><button className="close-btn" onClick={onClose} aria-label="Close">×</button></div>
        {error && <p className="notice error">{error}</p>}
        {days.length === 0 && !error ? <p className="empty-state">Loading itinerary…</p> : days.map(day => (
          <div className="day-block" key={day}><h3>Day {day}</h3>{items.filter(item => item.day_number === day).map(item => <article className="activity" key={item.id}><time>{item.activity_time || 'Flexible'}</time><div><h4>{item.activity}</h4>{item.notes && <p>{item.notes}</p>}</div></article>)}</div>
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
    setTrips(current => [{ id: result.trip_id, title: result.title, description: result.summary, created_at: new Date().toISOString() }, ...current])
    setSelectedTrip({ id: result.trip_id, title: result.title, description: result.summary })
  }

  return (
    <div className="app-shell">
      <header className="navbar"><a className="brand" href="#top">Split<span>Trip.</span></a><nav><a className="active" href="#top">Dashboard</a><a href="#planner">Plan a Trip</a><a href="#my-trips">My Trips</a></nav><div className="user-area"><span className="avatar">{user.username?.[0]?.toUpperCase() || 'S'}</span><span className="user-name">{user.username}</span><button onClick={onLogout} className="logout-btn">Sign out</button></div></header>
      <main className="container" id="top">
        <div className="welcome"><div><span className="eyebrow">YOUR TRAVEL COMPANION</span><h2>Welcome back, {user.username}.</h2><p>Every good trip starts with a plan. Here's yours.</p></div><span className="welcome-sparkle">✦</span></div>
        <TripGenerator user={user} onGenerated={generated} />
        <section className="recent-trips" id="my-trips"><div className="section-heading"><div><span className="eyebrow">THE ADVENTURES</span><h2>Your trips</h2><p>All your saved travel plans, in one place.</p></div><button className="text-btn" onClick={loadTrips}>↻ Refresh</button></div>
          {error && <p className="notice error">{error}</p>}
          {loading ? <p className="empty-state">Loading your trips…</p> : trips.length === 0 ? <div className="empty-state"><span>🧭</span><h3>No trips yet</h3><p>Generate your first itinerary above. Your future self will appreciate the organisation.</p></div> : <div className="trip-grid">{trips.map((trip, index) => <button className="trip-card" key={trip.id} onClick={() => setSelectedTrip(trip)}><span className={`trip-art art-${index % 3}`}>{['✦','⌁','⌖'][index % 3]}</span><span className="trip-card-content"><span className="trip-label">SAVED TRIP</span><strong>{trip.title}</strong><span className="trip-description">{trip.description || 'Your travel plan is ready.'}</span><span className="trip-open">View itinerary ↗</span></span></button>)}</div>}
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

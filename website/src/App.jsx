import { useEffect, useMemo, useState } from 'react'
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

const money = amount => `₹${Number(amount || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`
const displayDate = value => value ? new Date(`${value.slice(0, 10)}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : ''

async function fetchUserTrips(userId) {
  return api(`/api/trips?user_id=${userId}`)
}

async function fetchTripExpenses(tripId) {
  const [expenses, balanceResult, settlements, members] = await Promise.all([
    api(`/api/trips/${tripId}/expenses`),
    api(`/api/trips/${tripId}/balances`),
    api(`/api/trips/${tripId}/settlements`),
    api(`/api/trips/${tripId}/members`),
  ])
  return { expenses, balances: balanceResult.balances, settlements, members }
}

function Brand({ compact = false }) {
  return <a className={`brand${compact ? ' brand-compact' : ''}`} href="#top" aria-label="SplitTrip home"><span className="brand-mark">s</span><span>splittrip</span></a>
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
    <main className="auth-page">
      <section className="auth-card">
        <aside className="auth-story">
          <Brand />
          <div className="auth-story-copy">
            <span className="eyebrow eyebrow-light">A JOURNAL FOR THE JOURNEYS AHEAD</span>
            <h1>Go somewhere.<br />Make it a story.</h1>
            <p>Thoughtful plans, good company, and the little details that make a trip yours.</p>
          </div>
          <div className="auth-postcard" aria-hidden="true">
            <span className="postcard-sun" />
            <span className="postcard-hill postcard-hill-back" />
            <span className="postcard-hill postcard-hill-front" />
            <span className="postcard-stamp">✳</span>
            <span className="postcard-caption">somewhere new</span>
          </div>
          <span className="auth-story-foot">PLAN THE GOOD PARTS. SHARE THE REST.</span>
        </aside>
        <form className="auth-form" onSubmit={submit}>
          <div className="auth-tabs" role="tablist" aria-label="Account options">
            <button type="button" className={mode === 'login' ? 'selected' : ''} onClick={() => { setMode('login'); setError('') }}>Sign in</button>
            <button type="button" className={mode === 'register' ? 'selected' : ''} onClick={() => { setMode('register'); setError('') }}>Create account</button>
          </div>
          <span className="eyebrow">{mode === 'login' ? 'YOUR NEXT CHAPTER' : 'START YOUR JOURNAL'}</span>
          <h2>{mode === 'login' ? 'Welcome back' : 'Let’s get you going'}</h2>
          <p className="auth-intro">{mode === 'login' ? 'Pick up right where your next adventure begins.' : 'Create an account to start planning together.'}</p>
          {mode === 'register' && <label>Your name<input required value={username} onChange={e => setUsername(e.target.value)} placeholder="e.g. Sam" autoComplete="name" /></label>}
          <label>Email address<input required type="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="you@example.com" autoComplete="email" /></label>
          <label>Password<input required minLength={8} type="password" value={password} onChange={e => setPassword(e.target.value)} placeholder="At least 8 characters" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} /></label>
          {error && <p className="notice error" role="alert">{error}</p>}
          <button className="primary-btn" disabled={busy}>{busy ? 'One moment…' : mode === 'login' ? <>Sign in <span>→</span></> : 'Create my account →'}</button>
          <p className="form-footnote">Your password is stored as a secure hash by the backend.</p>
        </form>
      </section>
    </main>
  )
}

function TripGenerator({ user, onGenerated }) {
  const [today] = useState(() => localDateString(new Date()))
  const [defaultDate] = useState(() => {
    const futureDate = new Date()
    futureDate.setDate(futureDate.getDate() + 14)
    return localDateString(futureDate)
  })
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
    <section className="planner-section" id="planner">
      <div className="planner-intro">
        <span className="eyebrow">YOUR NEXT ADVENTURE</span>
        <h2>Start with a place.<br /><em>See where it takes you.</em></h2>
        <p>Share a few details and we’ll shape them into a day-by-day itinerary made for your kind of trip.</p>
        <div className="planner-note"><span className="note-icon">✳</span><span><strong>A little context goes a long way</strong><small>Dates, travel pace and interests help make your plan feel like yours.</small></span></div>
        <div className="planner-doodle" aria-hidden="true"><span>✦</span><span>⌁</span><span>✳</span></div>
      </div>
      <form className="trip-form" onSubmit={submit}>
        <div className="form-heading">
          <div><span className="eyebrow">THE FIRST FEW DETAILS</span><h3>Where are we headed?</h3></div>
          <span className="form-step">01 <i>/ 02</i></span>
        </div>
        <label>Destination<input required maxLength={120} value={destination} onChange={e => setDestination(e.target.value)} placeholder="A city, coast, or little hideaway" /></label>
        <div className="form-row">
          <label>Departure date<input required type="date" min={today} value={startDate} onChange={e => setStartDate(e.target.value)} /></label>
          <label>How long?<select value={days} onChange={e => setDays(e.target.value)}>{[1,2,3,4,5,6,7,8,9,10,12,14].map(n => <option key={n} value={n}>{n} {n === 1 ? 'day' : 'days'}</option>)}</select></label>
        </div>
        <div className="form-row">
          <label>Travellers<input required type="number" min="1" max="30" value={travellers} onChange={e => setTravellers(e.target.value)} /></label>
          <label>Budget per person <span className="label-optional">(optional)</span><div className="input-prefix"><span>₹</span><input type="number" min="1" step="1" value={budget} onChange={e => setBudget(e.target.value)} placeholder="Your comfort zone" /></div></label>
        </div>
        <p className="date-hint"><span>↳</span> Your trip wraps up on <strong>{displayDate(localDateString(endDate))}</strong></p>
        <div className="form-divider"><span>MAKE IT YOUR KIND OF TRIP</span><span className="divider-line" /></div>
        <div className="form-row">
          <label>Where you’ll stay<select value={accommodation} onChange={e => setAccommodation(e.target.value)}><option value="hotel">Hotel</option><option value="hostel">Hostel</option><option value="resort">Resort</option><option value="homestay">Homestay</option><option value="vacation_rental">Vacation rental / Airbnb</option><option value="friends_family">Friends or family</option><option value="undecided">Not decided yet</option></select></label>
          <label>Your pace<select value={schedule} onChange={e => setSchedule(e.target.value)}><option value="relaxed">Slow & easy</option><option value="balanced">A bit of everything</option><option value="packed">Make the most of it</option></select></label>
        </div>
        <label>What are you in the mood for?<textarea rows="2" value={preferences} onChange={e => setPreferences(e.target.value)} placeholder="Beach mornings, little cafes, a bit of history…" /></label>
        <button type="button" className="advanced-toggle" aria-expanded={showMore} onClick={() => setShowMore(value => !value)}>{showMore ? '− A few more details' : '+ A few more details'}</button>
        {showMore && <div className="advanced-fields">
          <div className="form-row">
            <label>Getting around<select value={transport} onChange={e => setTransport(e.target.value)}><option value="flexible">I’m flexible</option><option value="walking_public">Walking + public transport</option><option value="rental_two_wheeler">Rental two-wheeler</option><option value="rental_car">Rental car</option><option value="taxi">Taxi / cab</option><option value="private_vehicle">Own / private vehicle</option></select></label>
            <label>Dietary needs <span className="label-optional">(optional)</span><input value={dietary} onChange={e => setDietary(e.target.value)} placeholder="Vegetarian, vegan…" /></label>
          </div>
          <label>How should places be grouped?<select value={grouping} onChange={e => setGrouping(e.target.value)}><option value="proximity">Keep nearby places together</option><option value="interests">Group by activity type</option><option value="balanced">A balanced mix</option></select></label>
        </div>}
        {error && <p className="notice error" role="alert">{error}</p>}
        <button className="primary-btn planner-submit" disabled={busy}>{busy ? <><span className="spinner" /> Finding your next favorite place…</> : <>Make my itinerary <span>↗</span></>}</button>
        <p className="form-footnote">Your budget guides activity planning; accommodation isn’t booked or priced.</p>
      </form>
    </section>
  )
}

function ExpenseForm({ trip, members, user, expense, onSave, onCancel }) {
  const [description, setDescription] = useState(expense?.description || '')
  const [amount, setAmount] = useState(expense?.amount || '')
  const [paidBy, setPaidBy] = useState(String(expense?.paid_by || user.id))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const body = { description: description.trim(), amount, paid_by: Number(paidBy) }
    try {
      await api(expense ? `/api/expenses/${expense.id}` : `/api/trips/${trip.id}/expenses`, {
        method: expense ? 'PATCH' : 'POST',
        body: JSON.stringify(body),
      })
      await onSave()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="expense-form" onSubmit={submit}>
      <div className="inline-form-heading"><div><span className="eyebrow">{expense ? 'UPDATE THE DETAILS' : 'ADD TO THE SHARED TAB'}</span><h4>{expense ? 'Edit expense' : 'New expense'}</h4></div><button type="button" className="close-btn" onClick={onCancel} aria-label="Close expense form">×</button></div>
      <label>What was it for?<input required maxLength={255} value={description} onChange={e => setDescription(e.target.value)} placeholder="Dinner after the long walk" /></label>
      <div className="form-row">
        <label>Amount (₹)<input required type="number" min="0.01" step="0.01" value={amount} onChange={e => setAmount(e.target.value)} placeholder="0.00" /></label>
        <label>Who paid?<select required value={paidBy} onChange={e => setPaidBy(e.target.value)}>{members.map(member => <option key={member.id} value={member.id}>{member.username}</option>)}</select></label>
      </div>
      {error && <p className="notice error" role="alert">{error}</p>}
      <p className="form-footnote">Split equally among the {members.length} trip {members.length === 1 ? 'member' : 'members'}.</p>
      <button className="primary-btn" disabled={busy}>{busy ? 'Saving…' : expense ? 'Save changes' : 'Add expense'}</button>
    </form>
  )
}

function SettlementForm({ trip, members, onSave, onCancel }) {
  const [paidBy, setPaidBy] = useState('')
  const [paidTo, setPaidTo] = useState('')
  const [amount, setAmount] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      await api(`/api/trips/${trip.id}/settlements`, {
        method: 'POST',
        body: JSON.stringify({ paid_by: Number(paidBy), paid_to: Number(paidTo), amount, note: note.trim() }),
      })
      await onSave()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="expense-form settlement-form" onSubmit={submit}>
      <div className="inline-form-heading"><div><span className="eyebrow">CLOSE THE LOOP</span><h4>Record a settlement</h4></div><button type="button" className="close-btn" onClick={onCancel} aria-label="Close settlement form">×</button></div>
      <div className="form-row">
        <label>Who paid?<select required value={paidBy} onChange={e => setPaidBy(e.target.value)}><option value="">Choose a traveller</option>{members.map(member => <option key={member.id} value={member.id}>{member.username}</option>)}</select></label>
        <label>Who received it?<select required value={paidTo} onChange={e => setPaidTo(e.target.value)}><option value="">Choose a traveller</option>{members.filter(member => String(member.id) !== paidBy).map(member => <option key={member.id} value={member.id}>{member.username}</option>)}</select></label>
      </div>
      <div className="form-row">
        <label>Amount (₹)<input required type="number" min="0.01" step="0.01" value={amount} onChange={e => setAmount(e.target.value)} placeholder="0.00" /></label>
        <label>Note <span className="label-optional">(optional)</span><input maxLength={255} value={note} onChange={e => setNote(e.target.value)} placeholder="Thanks for covering dinner" /></label>
      </div>
      {error && <p className="notice error" role="alert">{error}</p>}
      <button className="primary-btn" disabled={busy || !paidBy || !paidTo || paidBy === paidTo}>{busy ? 'Saving…' : 'Record settlement'}</button>
    </form>
  )
}

function ExpensesPanel({ trip, user }) {
  const [data, setData] = useState({ expenses: [], balances: [], settlements: [], members: [] })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [formMode, setFormMode] = useState('')
  const [editingExpense, setEditingExpense] = useState(null)
  const [expandedExpense, setExpandedExpense] = useState(null)
  const [splitDetails, setSplitDetails] = useState({})
  const [busyExpense, setBusyExpense] = useState(null)

  useEffect(() => {
    fetchTripExpenses(trip.id).then(setData).catch(err => setError(err.message)).finally(() => setLoading(false))
  }, [trip.id])

  async function loadData() {
    setLoading(true)
    setError('')
    try {
      setData(await fetchTripExpenses(trip.id))
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }
  const totalSpent = useMemo(() => data.expenses.reduce((total, item) => total + Number(item.amount), 0), [data.expenses])

  async function toggleSplits(expenseId) {
    if (expandedExpense === expenseId) {
      setExpandedExpense(null)
      return
    }
    setExpandedExpense(expenseId)
    if (!splitDetails[expenseId]) {
      try {
        const details = await api(`/api/expenses/${expenseId}/splits`)
        setSplitDetails(current => ({ ...current, [expenseId]: details }))
      } catch (err) {
        setError(err.message)
      }
    }
  }

  async function deleteExpense(expenseId) {
    if (!window.confirm('Delete this expense and its equal split?')) return
    setBusyExpense(expenseId)
    setError('')
    try {
      await api(`/api/expenses/${expenseId}`, { method: 'DELETE' })
      setSplitDetails(current => {
        const next = { ...current }
        delete next[expenseId]
        return next
      })
      await loadData()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusyExpense(null)
    }
  }

  async function saved() {
    setFormMode('')
    setEditingExpense(null)
    await loadData()
  }

  if (loading) return <div className="panel-loading"><span className="spinner spinner-dark" /> Gathering the shared tab…</div>

  return (
    <section className="expenses-panel">
      <div className="expense-overview">
        <div className="expense-total"><span className="eyebrow eyebrow-light">THE WHOLE TRIP</span><small>Total shared spend</small><strong>{money(totalSpent)}</strong><span>{data.expenses.length} {data.expenses.length === 1 ? 'expense' : 'expenses'} · split equally</span></div>
        <div className="expense-overview-note"><span className="note-icon note-icon-light">↗</span><div><strong>Good trips are better shared.</strong><p>Keep track of what everyone covered, and settle up whenever you’re ready.</p></div></div>
      </div>
      {error && <p className="notice error" role="alert">{error}<button className="notice-retry" onClick={loadData}>Try again</button></p>}
      <section className="balance-section">
        <div className="subsection-heading"><div><span className="eyebrow">THE GROUP TAB</span><h3>Where everyone stands</h3></div></div>
        {data.balances.length ? <div className="balance-grid">{data.balances.map(balance => {
          const value = Number(balance.net_balance)
          return <article className="balance-card" key={balance.user_id}><span className="mini-avatar">{balance.username?.[0]?.toUpperCase()}</span><div><strong>{balance.username}{balance.user_id === user.id ? <small> · you</small> : ''}</strong><span>{money(balance.total_paid)} paid · {money(balance.total_owed)} share</span></div><b className={value > 0 ? 'balance-positive' : value < 0 ? 'balance-negative' : 'balance-even'}>{value > 0 ? `+${money(value)}` : value < 0 ? `−${money(Math.abs(value))}` : 'All square'}</b></article>
        })}</div> : <p className="empty-inline">No travellers have joined this trip yet.</p>}
      </section>
      <section className="expense-list-section">
        <div className="subsection-heading expense-list-heading"><div><span className="eyebrow">LITTLE THINGS, ADDED UP</span><h3>Trip expenses</h3></div><button className="secondary-btn" onClick={() => { setFormMode(formMode === 'expense' ? '' : 'expense'); setEditingExpense(null) }}>＋ Add expense</button></div>
        {formMode === 'expense' && <ExpenseForm trip={trip} members={data.members} user={user} onSave={saved} onCancel={() => setFormMode('')} />}
        {editingExpense && <ExpenseForm key={editingExpense.id} trip={trip} members={data.members} user={user} expense={editingExpense} onSave={saved} onCancel={() => setEditingExpense(null)} />}
        {data.expenses.length ? <div className="expense-list">{data.expenses.map(expense => {
          const payer = data.members.find(member => member.id === expense.paid_by)
          return <article className="expense-item" key={expense.id}>
            <button className="expense-main" onClick={() => toggleSplits(expense.id)} aria-expanded={expandedExpense === expense.id}>
              <span className="expense-icon">↗</span><span className="expense-title"><strong>{expense.description}</strong><small>Paid by {payer?.username || 'a traveller'} · {displayDate(expense.created_at?.slice(0, 10))}</small></span><strong className="expense-amount">{money(expense.amount)}</strong><span className="expense-chevron">{expandedExpense === expense.id ? '−' : '+'}</span>
            </button>
            <div className="expense-actions"><button onClick={() => { setFormMode(''); setEditingExpense(expense) }}>Edit</button><button disabled={busyExpense === expense.id} onClick={() => deleteExpense(expense.id)}>{busyExpense === expense.id ? 'Removing…' : 'Remove'}</button></div>
            {expandedExpense === expense.id && <div className="split-details"><span className="split-caption">EQUAL SHARE · {splitDetails[expense.id]?.length || data.members.length} PEOPLE</span>{splitDetails[expense.id] ? splitDetails[expense.id].map(split => <div className="split-row" key={split.id}><span>{split.username}{split.user_id === expense.paid_by ? ' · paid' : ''}</span><strong>{money(split.owed_amount)}</strong></div>) : <span className="split-loading">Loading split…</span>}</div>}
          </article>
        })}</div> : <div className="expense-empty"><span>✳</span><strong>No shared expenses yet</strong><p>Add the first one when the trip tab starts.</p></div>}
      </section>
      <section className="settlement-section">
        <div className="subsection-heading expense-list-heading"><div><span className="eyebrow">ALL CAUGHT UP</span><h3>Settlements</h3></div><button className="secondary-btn secondary-btn-soft" onClick={() => setFormMode(formMode === 'settlement' ? '' : 'settlement')}>＋ Record payment</button></div>
        {formMode === 'settlement' && <SettlementForm trip={trip} members={data.members} onSave={saved} onCancel={() => setFormMode('')} />}
        {data.settlements.length ? <div className="settlement-list">{data.settlements.map(item => <article className="settlement-item" key={item.id}><span className="settlement-check">✓</span><div><strong>{item.paid_by_username} paid {item.paid_to_username}</strong><small>{item.note || 'Trip settlement'} · {displayDate(item.created_at?.slice(0, 10))}</small></div><b>{money(item.amount)}</b></article>)}</div> : <p className="empty-inline">Payments you record will show up here.</p>}
      </section>
      <p className="expense-disclaimer">Expenses are split equally across trip members. Balances reflect shared expenses and recorded settlements.</p>
    </section>
  )
}

function TripDetails({ trip, user, onClose }) {
  const [items, setItems] = useState([])
  const [error, setError] = useState('')
  const [tab, setTab] = useState('itinerary')
  const [itineraryLoading, setItineraryLoading] = useState(true)

  useEffect(() => {
    api(`/api/trips/${trip.id}/itinerary`).then(setItems).catch(err => setError(err.message)).finally(() => setItineraryLoading(false))
  }, [trip.id])
  const days = [...new Set(items.map(item => item.day_number))].sort((a, b) => a - b)
  const start = trip.start_date ? displayDate(trip.start_date) : null
  const count = trip.duration_days || trip.days || days.length

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}>
      <section className="trip-modal" role="dialog" aria-modal="true" aria-label={`${trip.title} trip details`}>
        <div className="trip-cover">
          <div><span className="eyebrow eyebrow-light">THE TRIP JOURNAL</span><h2>{trip.title}</h2><p>{trip.description || trip.summary}</p></div>
          <button className="close-btn close-btn-light" onClick={onClose} aria-label="Close">×</button>
          <span className="cover-sun" aria-hidden="true">✳</span>
        </div>
        <div className="trip-meta-grid">
          {start && <span><small>WHEN</small><strong>{start}</strong></span>}
          {count > 0 && <span><small>HOW LONG</small><strong>{count} {count === 1 ? 'day' : 'days'}</strong></span>}
          {trip.traveller_count && <span><small>THE CREW</small><strong>{trip.traveller_count} {trip.traveller_count === 1 ? 'traveller' : 'travellers'}</strong></span>}
          {trip.accommodation_type && <span><small>STAY</small><strong>{trip.accommodation_type.replaceAll('_', ' ')}</strong></span>}
          {trip.status && <span><small>STATUS</small><strong className={trip.status === 'Upcoming' ? 'status-upcoming' : 'status-normal'}>{trip.status}</strong></span>}
        </div>
        {trip.planner_stats && <details className="planner-stats"><summary>How the itinerary came together</summary><span>{trip.planner_stats.selected_count} places selected from {trip.planner_stats.candidate_count} candidates</span><span>Estimated attraction cost: {money(trip.planner_stats.estimated_attraction_cost_inr)} per person</span></details>}
        <div className="detail-tabs" role="tablist" aria-label="Trip details"><button className={tab === 'itinerary' ? 'active' : ''} role="tab" aria-selected={tab === 'itinerary'} onClick={() => setTab('itinerary')}>Itinerary <span>{days.length}</span></button><button className={tab === 'expenses' ? 'active' : ''} role="tab" aria-selected={tab === 'expenses'} onClick={() => setTab('expenses')}>Shared expenses</button></div>
        {tab === 'itinerary' ? <div className="itinerary-content">
          {error && <p className="notice error" role="alert">{error}</p>}
          {itineraryLoading ? <div className="panel-loading"><span className="spinner spinner-dark" /> Gathering your plans…</div> : days.length === 0 ? <div className="expense-empty"><span>⌁</span><strong>Your itinerary is taking shape</strong><p>There aren’t any saved activities for this trip yet.</p></div> : days.map((day, index) => {
            const activities = items.filter(item => item.day_number === day)
            return <section className={`day-block day-tone-${index % 3}`} key={day}><div className="day-heading"><span className="day-number">{String(day).padStart(2, '0')}</span><div><span className="eyebrow">A DAY TO REMEMBER</span><h3>Day {day}</h3></div><span className="day-count">{activities.length} {activities.length === 1 ? 'stop' : 'stops'}</span></div>{activities.map((item, itemIndex) => <article className="activity" key={item.id}><span className="activity-marker">{String(itemIndex + 1).padStart(2, '0')}</span><div className="activity-body">{item.activity_time && <time>{item.activity_time}</time>}<h4>{item.activity}</h4>{item.notes && <details className="activity-details"><summary>A note for this stop</summary><p>{item.notes}</p></details>}</div></article>)}</section>
          })}
        </div> : <ExpensesPanel trip={trip} user={user} />}
      </section>
    </div>
  )
}

function Dashboard({ user, onLogout }) {
  const [today] = useState(() => localDateString(new Date()))
  const [trips, setTrips] = useState([])
  const [selectedTrip, setSelectedTrip] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    fetchUserTrips(user.id).then(setTrips).catch(err => setError(err.message)).finally(() => setLoading(false))
  }, [user.id])

  async function loadTrips() {
    setLoading(true)
    setError('')
    try { setTrips(await fetchUserTrips(user.id)) }
    catch (err) { setError(err.message) }
    finally { setLoading(false) }
  }

  function generated(result) {
    const newTrip = { ...result, id: result.trip_id, description: result.summary, created_at: new Date().toISOString() }
    setTrips(current => [newTrip, ...current])
    setSelectedTrip(newTrip)
  }

  const upcoming = trips.filter(trip => trip.start_date && trip.start_date >= today).sort((a, b) => a.start_date.localeCompare(b.start_date))[0]

  return (
    <div className="app-shell" id="top">
      <header className="navbar">
        <Brand />
        <nav aria-label="Main navigation"><a className="active" href="#top">My journal</a><a href="#my-trips">My trips</a><a href="#planner">Plan a trip</a></nav>
        <div className="user-area"><span className="avatar">{user.username?.[0]?.toUpperCase() || 'S'}</span><span className="user-name">{user.username}</span><button onClick={onLogout} className="logout-btn">Sign out <span>↗</span></button></div>
      </header>
      <main className="container">
        <section className="welcome">
          <div><span className="eyebrow">YOUR LITTLE CORNER OF THE WORLD</span><h1>Welcome back, {user.username?.split(' ')[0] || 'traveller'}<span className="welcome-period">.</span></h1><p>Keep the plans, the people, and the good bits all in one place.</p></div>
          <a className="welcome-cta" href="#planner"><span>＋</span> Create a trip <b>↗</b></a>
        </section>
        {upcoming && <button className="upcoming-strip" onClick={() => setSelectedTrip(upcoming)}><span className="upcoming-pin">↗</span><span><small>NEXT UP ON YOUR CALENDAR</small><strong>{upcoming.title}</strong></span><span className="upcoming-date">{displayDate(upcoming.start_date)}</span><span className="upcoming-arrow">↗</span></button>}
        <TripGenerator user={user} onGenerated={generated} />
        <section className="recent-trips" id="my-trips">
          <div className="section-heading"><div><span className="eyebrow">COLLECTING PLACES</span><h2>Your travel journal</h2><p>Every trip starts somewhere. Here are the ones you’ve saved.</p></div><button className="text-btn" onClick={loadTrips}>↻ Refresh</button></div>
          {error && <p className="notice error" role="alert">{error}</p>}
          {loading ? <div className="loading-trips"><span className="spinner spinner-dark" /> Finding your trips…</div> : trips.length === 0 ? <div className="empty-state"><span className="empty-compass">⌖</span><div><span className="eyebrow">PAGE ONE</span><h3>Your next story starts here.</h3><p>Plan a trip and it’ll find a home in your journal. No plans yet? That’s a lovely place to start.</p><a className="secondary-btn" href="#planner">Dream up a trip <span>↗</span></a></div></div> : <div className="trip-grid">{trips.map((trip, index) => <button className={`trip-card trip-card-${index % 3}`} key={trip.id} onClick={() => setSelectedTrip(trip)}>
            <span className={`trip-art art-${index % 3}`}><span className="trip-art-mark" aria-hidden="true">{['✳','⌁','✦'][index % 3]}</span><span className="trip-art-label">POSTCARD NO. {String(index + 1).padStart(2, '0')}</span><span className="trip-art-location">⌖ {trip.destination || trip.title}</span></span>
            <span className="trip-card-content"><span className="trip-card-top"><span className="trip-label">{trip.status === 'Completed' ? 'A MEMORY' : 'ON THE HORIZON'}</span><span className={`trip-status ${trip.status === 'Upcoming' ? 'status-upcoming' : ''}`}>{trip.status || 'Planned'}</span></span><strong>{trip.title}</strong><span className="trip-description">{trip.description || trip.summary || 'Your itinerary is ready to explore.'}</span><span className="trip-card-meta">{trip.start_date ? displayDate(trip.start_date) : 'Date to be decided'}{trip.traveller_count ? ` · ${trip.traveller_count} ${trip.traveller_count === 1 ? 'traveller' : 'travellers'}` : ''}</span><span className="trip-open">Open trip <span>↗</span></span></span>
          </button>)}</div>}
        </section>
      </main>
      <footer><Brand compact /><span>Made for the places that stay with you.</span><span className="footer-year">SPLITTRIP · 2026</span></footer>
      {selectedTrip && <TripDetails key={selectedTrip.id} trip={selectedTrip} user={user} onClose={() => setSelectedTrip(null)} />}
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
  return user ? <Dashboard user={user} onLogout={logout} /> : <AuthPanel onAuthenticated={setUser} />
}

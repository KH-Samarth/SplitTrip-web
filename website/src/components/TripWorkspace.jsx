import { useEffect, useState } from 'react'
import { api } from '../api'
import ReceivedInvitations from './ReceivedInvitations'
import TripExpenses from './TripExpenses'
import TripItinerary from './TripItinerary'
import TripMembers from './TripMembers'
import TripOverview from './TripOverview'
import './TripWorkspace.css'

const sections = [
  { id: 'overview', label: 'Overview' },
  { id: 'itinerary', label: 'Itinerary' },
  { id: 'expenses', label: 'Expenses' },
  { id: 'members', label: 'Members' },
]

export default function TripWorkspace({ tripId, initialTrip, user, authError, onDashboard, onLogout }) {
  const [trip, setTrip] = useState(initialTrip || null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [activeSection, setActiveSection] = useState('overview')
  const [reloadVersion, setReloadVersion] = useState(0)

  useEffect(() => {
    let active = true
    api(`/api/trips/${tripId}`)
      .then(result => {
        if (active) {
          setTrip({
            ...initialTrip,
            ...result,
            destination: result.destination || initialTrip?.destination,
            planner_stats: result.planner_stats || initialTrip?.planner_stats,
          })
        }
      })
      .catch(err => { if (active) setError(err.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [tripId, initialTrip, reloadVersion])

  return (
    <div className="workspace-shell">
      <header className="workspace-topbar">
        <button className="workspace-brand brand" onClick={onDashboard} aria-label="Return to SplitTrip dashboard">
          <span className="brand-mark">s</span><span>splittrip</span>
        </button>
        <div className="workspace-user">
          <ReceivedInvitations />
          <span className="avatar">{user.username?.[0]?.toUpperCase() || 'S'}</span>
          <span className="user-name">{user.username}</span>
          <button onClick={onLogout} className="logout-btn">Sign out <span>↗</span></button>
        </div>
      </header>

      <main className="workspace-main">
        {authError && <p className="notice error workspace-error" role="alert">{authError}</p>}
        <button className="workspace-back text-btn" onClick={onDashboard}>← My journal</button>
        {loading && !trip && <div className="workspace-state"><span className="spinner spinner-dark" /> Finding your trip…</div>}
        {error && <p className="notice error workspace-error" role="alert">{error}<button className="notice-retry" onClick={() => { setError(''); setLoading(true); setReloadVersion(value => value + 1) }}>Try again</button></p>}
        {!loading && !trip && !error && <div className="workspace-state">This trip could not be found.</div>}
        {trip && <>
          <section className="workspace-cover">
            <div className="workspace-cover-copy">
              <span className="eyebrow eyebrow-light">YOUR TRIP JOURNAL</span>
              <p className="workspace-destination">⌖ {trip.destination || trip.title}</p>
              <h1>{trip.title}</h1>
              <p className="workspace-summary">{trip.description || trip.summary || 'A new journey, ready to take shape.'}</p>
            </div>
            <span className="workspace-cover-mark" aria-hidden="true">✳</span>
            {trip.status && <span className="workspace-status">{trip.status}</span>}
          </section>

          <nav className="workspace-tabs" aria-label="Trip workspace sections">
            {sections.map(section => <button
              key={section.id}
              className={activeSection === section.id ? 'active' : ''}
              aria-current={activeSection === section.id ? 'page' : undefined}
              onClick={() => setActiveSection(section.id)}
            >{section.label}</button>)}
          </nav>

          <div className="workspace-content">
            {activeSection === 'overview' && <TripOverview trip={trip} />}
            {activeSection === 'itinerary' && <TripItinerary trip={trip} />}
            {activeSection === 'expenses' && <TripExpenses trip={trip} user={user} />}
            {activeSection === 'members' && <TripMembers trip={trip} user={user} />}
          </div>
        </>}
      </main>
      <footer className="workspace-footer"><span>Made for the places that stay with you.</span><span className="footer-year">SPLITTRIP · 2026</span></footer>
    </div>
  )
}

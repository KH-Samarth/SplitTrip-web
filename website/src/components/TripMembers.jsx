import { useEffect, useState } from 'react'
import { api } from '../api'

export default function TripMembers({ trip }) {
  const [members, setMembers] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [reloadVersion, setReloadVersion] = useState(0)

  useEffect(() => {
    let active = true
    api(`/api/trips/${trip.id}/members`)
      .then(result => { if (active) setMembers(result) })
      .catch(err => { if (active) setError(err.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [trip.id, reloadVersion])

  return (
    <section className="workspace-section-content members-section">
      <div className="workspace-section-heading"><span className="eyebrow">THE CREW</span><h2>Trip members</h2><p>The people sharing this journey.</p></div>
      {error && <p className="notice error" role="alert">{error}<button className="notice-retry" onClick={() => { setError(''); setLoading(true); setReloadVersion(value => value + 1) }}>Try again</button></p>}
      {loading ? <div className="panel-loading"><span className="spinner spinner-dark" /> Finding your travel crew…</div> : members.length ? <div className="members-grid">
        {members.map(member => <article className="member-card" key={member.id}>
          <span className="mini-avatar">{member.username?.[0]?.toUpperCase() || '?'}</span>
          <div><strong>{member.username}</strong><span>{member.email}</span></div>
        </article>)}
      </div> : <div className="expense-empty"><span>✳</span><strong>No members yet</strong><p>There aren’t any travellers listed for this trip.</p></div>}
    </section>
  )
}

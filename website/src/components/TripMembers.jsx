import { useEffect, useState } from 'react'
import {
  cancelTripInvitation,
  fetchTripInvitations,
  fetchTripMembers,
  inviteTripMember,
  removeTripMember,
} from '../api'

export default function TripMembers({ trip, user }) {
  const [members, setMembers] = useState([])
  const [invitations, setInvitations] = useState([])
  const [username, setUsername] = useState('')
  const [loading, setLoading] = useState(true)
  const [busyAction, setBusyAction] = useState('')
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [reloadVersion, setReloadVersion] = useState(0)
  const isOwner = Number(trip.created_by) === Number(user.id)
  const capacity = Number(trip.traveller_count)
  const capacityFull = Number.isFinite(capacity)
    && capacity > 0
    && members.length + invitations.length >= capacity

  function reload() {
    setLoading(true)
    setReloadVersion(value => value + 1)
  }

  useEffect(() => {
    let active = true
    const requests = [fetchTripMembers(trip.id)]
    if (isOwner) requests.push(fetchTripInvitations(trip.id))

    Promise.all(requests)
      .then(([memberResult, invitationResult = []]) => {
        if (active) {
          setMembers(memberResult)
          setInvitations(invitationResult)
        }
      })
      .catch(err => { if (active) setError(err.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [trip.id, isOwner, reloadVersion])

  async function invite(event) {
    event.preventDefault()
    setBusyAction('invite')
    setError('')
    setSuccess('')
    try {
      const result = await inviteTripMember(trip.id, username.trim())
      setUsername('')
      setSuccess(`Invitation sent to ${result.invited_username}.`)
      reload()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusyAction('')
    }
  }

  async function cancelInvitation(invitation) {
    if (!window.confirm(`Cancel the invitation to ${invitation.invited_username}?`)) return
    setBusyAction(`cancel-${invitation.id}`)
    setError('')
    setSuccess('')
    try {
      await cancelTripInvitation(trip.id, invitation.id)
      setSuccess(`Invitation to ${invitation.invited_username} cancelled.`)
      reload()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusyAction('')
    }
  }

  async function removeMember(member) {
    if (!window.confirm(`Remove ${member.username} from this trip?`)) return
    setBusyAction(`remove-${member.id}`)
    setError('')
    setSuccess('')
    try {
      await removeTripMember(trip.id, member.id)
      setSuccess(`${member.username} was removed from the trip.`)
      reload()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusyAction('')
    }
  }

  return (
    <section className="workspace-section-content members-section">
      <div className="workspace-section-heading">
        <span className="eyebrow">THE CREW</span>
        <h2>Trip members</h2>
        <p>The people sharing this journey.</p>
      </div>
      {error && <p className="notice error" role="alert">{error}</p>}
      {success && <p className="notice success" role="status">{success}</p>}
      {isOwner && capacityFull && <p className="notice capacity-notice" role="status">
        Trip is full. Its capacity is {capacity} {capacity === 1 ? 'member' : 'members'}, including pending invitations.
      </p>}
      {isOwner && <form className="member-invite-form" onSubmit={invite}>
        <label htmlFor="trip-invite-username">Invite someone by username</label>
        <div>
          <input
            id="trip-invite-username"
            autoComplete="off"
            value={username}
            onChange={event => setUsername(event.target.value)}
            placeholder="Their SplitTrip username"
            maxLength={100}
            disabled={capacityFull}
            required
          />
          <button className="primary-btn" disabled={Boolean(busyAction) || capacityFull || !username.trim()}>
            {busyAction === 'invite' ? 'Sending…' : 'Send invite'}
          </button>
        </div>
      </form>}
      {loading
        ? <div className="panel-loading"><span className="spinner spinner-dark" /> Finding your travel crew…</div>
        : <>
          <div className="member-list-heading">
            <h3>Current members</h3>
            <span>{members.length} {members.length === 1 ? 'traveller' : 'travellers'}</span>
          </div>
          {members.length
            ? <div className="members-grid">
              {members.map(member => {
                const isTripOwner = Number(member.id) === Number(trip.created_by)
                return <article className="member-card" key={member.id}>
                  <span className="mini-avatar">{member.username?.[0]?.toUpperCase() || '?'}</span>
                  <div><strong>{member.username}</strong><span>{isTripOwner ? 'Trip owner' : 'Member'}</span></div>
                  {!isTripOwner && isOwner && <button
                    className="member-action-btn"
                    disabled={Boolean(busyAction)}
                    onClick={() => removeMember(member)}
                  >{busyAction === `remove-${member.id}` ? 'Removing…' : 'Remove'}</button>}
                </article>
              })}
            </div>
            : <div className="expense-empty"><span>✳</span><strong>No members yet</strong><p>There aren’t any travellers listed for this trip.</p></div>}
          {isOwner && <div className="pending-invitations">
            <div className="member-list-heading">
              <h3>Pending invitations</h3>
              <span>{invitations.length}</span>
            </div>
            {invitations.length
              ? <div className="invitation-list">
                {invitations.map(invitation => <article className="invitation-card" key={invitation.id}>
                  <div><strong>{invitation.invited_username}</strong><span>Waiting for them to accept</span></div>
                  <button
                    className="member-action-btn"
                    disabled={Boolean(busyAction)}
                    onClick={() => cancelInvitation(invitation)}
                  >{busyAction === `cancel-${invitation.id}` ? 'Cancelling…' : 'Cancel invite'}</button>
                </article>)}
              </div>
              : <p className="invitation-empty">No invitations are waiting for a response.</p>}
          </div>}
        </>}
    </section>
  )
}

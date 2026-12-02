import { useEffect, useRef, useState } from 'react'
import { fetchReceivedInvitations, respondToTripInvitation } from '../api'

export default function ReceivedInvitations({ onResponded }) {
  const [invitations, setInvitations] = useState([])
  const [loading, setLoading] = useState(true)
  const [open, setOpen] = useState(false)
  const [busyId, setBusyId] = useState(null)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const rootRef = useRef(null)

  useEffect(() => {
    let active = true
    fetchReceivedInvitations()
      .then(result => { if (active) setInvitations(result) })
      .catch(err => { if (active) setError(err.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!open) return undefined

    function closeOutside(event) {
      if (!rootRef.current?.contains(event.target)) setOpen(false)
    }

    function closeOnEscape(event) {
      if (event.key === 'Escape') setOpen(false)
    }

    document.addEventListener('pointerdown', closeOutside)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('pointerdown', closeOutside)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [open])

  async function respond(invitation, action) {
    setBusyId(invitation.id)
    setError('')
    setSuccess('')
    try {
      await respondToTripInvitation(invitation.id, action)
      setInvitations(current => current.filter(item => item.id !== invitation.id))
      setSuccess(`Invitation ${action === 'accept' ? 'accepted' : 'declined'}.`)
      if (onResponded) await onResponded()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className={`received-invitations${open ? ' is-open' : ''}`} ref={rootRef}>
      <button
        className="received-invitations-toggle"
        type="button"
        aria-expanded={open}
        aria-controls="received-invitations-panel"
        onClick={() => setOpen(value => !value)}
      >
        Invitations
        {invitations.length > 0 && <span className="invitation-count">{invitations.length}</span>}
      </button>
      {open && <section
        className="received-invitations-panel"
        id="received-invitations-panel"
        aria-label="Received trip invitations"
      >
        <div className="received-invitations-heading">
          <strong>Your invitations</strong>
          <span>{invitations.length} pending</span>
        </div>
        {error && <p className="notice error" role="alert">{error}</p>}
        {success && <p className="notice success" role="status">{success}</p>}
        {loading
          ? <p className="invitation-panel-state"><span className="spinner spinner-dark" /> Loading invitations…</p>
          : invitations.length
            ? <div className="received-invitation-list">
              {invitations.map(invitation => <article className="received-invitation-card" key={invitation.id}>
                <strong>{invitation.trip_title}</strong>
                <span>Invited by {invitation.inviter_username}</span>
                <div>
                  <button
                    className="invitation-accept-btn"
                    disabled={busyId !== null}
                    onClick={() => respond(invitation, 'accept')}
                  >{busyId === invitation.id ? 'Saving…' : 'Accept'}</button>
                  <button
                    className="invitation-reject-btn"
                    disabled={busyId !== null}
                    onClick={() => respond(invitation, 'reject')}
                  >Reject</button>
                </div>
              </article>)}
            </div>
            : <p className="invitation-panel-state">No trip invitations right now.</p>}
      </section>}
    </div>
  )
}

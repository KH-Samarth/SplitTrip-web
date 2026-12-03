import { useEffect, useRef, useState } from 'react'

function getProfileInitials(user) {
  const displayName = user.full_name?.trim() || user.username || ''
  const words = displayName.trim().split(/\s+/).filter(Boolean)
  if (!words.length) return 'S'
  return words.length > 1
    ? `${words[0][0]}${words[words.length - 1][0]}`.toUpperCase()
    : words[0][0].toUpperCase()
}

export default function ProfileMenu({ user, onProfile, onLogout }) {
  const [open, setOpen] = useState(false)
  const menuRef = useRef(null)
  const pointerInteraction = useRef(false)

  useEffect(() => {
    if (!open) return undefined

    function closeOutside(event) {
      if (!menuRef.current?.contains(event.target)) setOpen(false)
    }

    document.addEventListener('pointerdown', closeOutside)
    return () => document.removeEventListener('pointerdown', closeOutside)
  }, [open])

  function goToProfile() {
    setOpen(false)
    onProfile()
  }

  function signOut() {
    setOpen(false)
    onLogout()
  }

  return (
    <div
      className={`profile-menu${open ? ' is-open' : ''}`}
      ref={menuRef}
      onPointerDownCapture={() => { pointerInteraction.current = true }}
      onClickCapture={() => { pointerInteraction.current = false }}
      onMouseEnter={() => {
        if (window.matchMedia('(hover: hover)').matches) setOpen(true)
      }}
      onMouseLeave={() => {
        if (!menuRef.current?.contains(document.activeElement)) setOpen(false)
      }}
      onFocus={() => {
        if (!pointerInteraction.current) setOpen(true)
      }}
      onBlur={event => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false)
      }}
    >
      <button
        type="button"
        className="profile-avatar-button"
        aria-label="Open your profile"
        onClick={goToProfile}
      >
        {getProfileInitials(user)}
      </button>
      <button
        type="button"
        className="profile-menu-toggle"
        aria-label="Toggle profile menu"
        aria-haspopup="true"
        aria-expanded={open}
        aria-controls="profile-menu-options"
        onClick={() => {
          if (window.matchMedia('(hover: hover)').matches) setOpen(true)
          else setOpen(value => !value)
        }}
      >⌄</button>
      <div className="profile-dropdown" id="profile-menu-options">
        <div className="profile-menu-identity">
          <strong>{user.username}</strong>
          <span>{user.email}</span>
        </div>
        <button type="button" onClick={goToProfile}>Profile</button>
        <button type="button" onClick={signOut}>Logout</button>
      </div>
    </div>
  )
}

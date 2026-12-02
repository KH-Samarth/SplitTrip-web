import { useEffect, useRef, useState } from 'react'
import './App.css'
import { api, displayDate, fetchUserTrips, localDateString } from './api'
import ReceivedInvitations from './components/ReceivedInvitations'
import TripWorkspace from './components/TripWorkspace'
import { useBrowserRouter } from './useBrowserRouter'

function Brand({ compact = false }) {
  return <a className={`brand${compact ? ' brand-compact' : ''}`} href="#top" aria-label="SplitTrip home"><span className="brand-mark">s</span><span>splittrip</span></a>
}

function normalizeUsername(value) {
  return value.normalize('NFC').trim()
}

function isValidUsername(value) {
  const characters = Array.from(value)
  return characters.length >= 1
    && characters.length <= 100
    && /[\p{L}\p{N}]/u.test(value)
    && !/[\p{C}]/u.test(value)
}

function useUsernameAvailability(value, enabled, currentUsername) {
  const normalized = normalizeUsername(value)
  const [checked, setChecked] = useState({ username: '', status: 'idle' })

  useEffect(() => {
    if (!enabled || !normalized
      || (currentUsername !== undefined
        && normalized === normalizeUsername(currentUsername))
      || !isValidUsername(normalized)) return undefined

    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      api(`/api/users/username-availability?username=${encodeURIComponent(normalized)}`, {
        signal: controller.signal,
      }).then(result => {
        setChecked({
          username: normalized,
          status: result.available ? 'available' : 'unavailable',
        })
      }).catch(error => {
        if (error.name !== 'AbortError') {
          setChecked({ username: normalized, status: 'error' })
        }
      })
    }, 350)

    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [normalized, enabled, currentUsername])

  if (!enabled || !normalized) return { status: 'idle' }
  if (currentUsername !== undefined
    && normalized === normalizeUsername(currentUsername)) {
    return { status: 'available', current: true }
  }
  if (!isValidUsername(normalized)) return { status: 'invalid' }
  if (checked.username !== normalized) return { status: 'checking' }
  return checked
}

function UsernameFeedback({ availability }) {
  const messages = {
    checking: ['checking', 'Checking username…'],
    available: ['available', availability.current ? 'This is your current username.' : 'Username is available.'],
    unavailable: ['unavailable', 'That username is already taken.'],
    invalid: ['invalid', 'Use 1–100 characters, include a letter or number, and avoid control characters.'],
    error: ['error', 'Could not check username availability.'],
  }
  const feedback = messages[availability.status]
  return feedback
    ? <small className={`username-feedback ${feedback[0]}`} role="status">{feedback[1]}</small>
    : null
}

function AuthPanel({ onAuthenticated }) {
  const [mode, setMode] = useState('login')
  const [fullName, setFullName] = useState('')
  const [username, setUsername] = useState('')
  const [usernameTouched, setUsernameTouched] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const usernameAvailability = useUsernameAvailability(
    username,
    mode === 'register' && usernameTouched,
  )

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    if (mode === 'register') {
      if (!fullName.trim() || fullName.trim().length > 150) {
        setError('Enter your full name (150 characters or fewer).')
        setBusy(false)
        return
      }
      if (!isValidUsername(normalizeUsername(username))) {
        setError('Enter a valid username.')
        setBusy(false)
        return
      }
      if (usernameAvailability.status !== 'available') {
        setError('Wait for a username availability check before creating your account.')
        setBusy(false)
        return
      }
      if (password !== confirmPassword) {
        setError('Password confirmation does not match.')
        setBusy(false)
        return
      }
    }
    try {
      await api(mode === 'login' ? '/api/users/login' : '/api/users', {
        method: 'POST',
        body: JSON.stringify(mode === 'login'
          ? { email, password }
          : {
            full_name: fullName.trim(),
            username: normalizeUsername(username),
            email,
            password,
            confirm_password: confirmPassword,
          }),
      })
      onAuthenticated(await api('/api/users/me'))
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
            <button type="button" className={mode === 'register' ? 'selected' : ''} onClick={() => { setMode('register'); setUsernameTouched(false); setError('') }}>Create account</button>
          </div>
          <span className="eyebrow">{mode === 'login' ? 'YOUR NEXT CHAPTER' : 'START YOUR JOURNAL'}</span>
          <h2>{mode === 'login' ? 'Welcome back' : 'Let’s get you going'}</h2>
          <p className="auth-intro">{mode === 'login' ? 'Pick up right where your next adventure begins.' : 'Create an account to start planning together.'}</p>
          {mode === 'register' && <>
            <label>Full name<input required maxLength={150} value={fullName} onChange={e => setFullName(e.target.value)} placeholder="e.g. Sam Traveler" autoComplete="name" /></label>
            <label>Username
              <input
                required
                maxLength={100}
                value={username}
                onChange={event => {
                  setUsername(event.target.value)
                  setUsernameTouched(true)
                  setError('')
                }}
                placeholder="Choose a username"
                autoComplete="username"
                aria-describedby="registration-username-feedback"
              />
              <span id="registration-username-feedback"><UsernameFeedback availability={usernameAvailability} /></span>
            </label>
          </>}
          <label>Email address<input required type="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="you@example.com" autoComplete="email" /></label>
          <label>Password<input required minLength={8} type="password" value={password} onChange={e => setPassword(e.target.value)} placeholder="At least 8 characters" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} /></label>
          {mode === 'register' && <label>Confirm password<input required minLength={8} type="password" value={confirmPassword} onChange={e => setConfirmPassword(e.target.value)} autoComplete="new-password" /></label>}
          {error && <p className="notice error" role="alert">{error}</p>}
          <button className="primary-btn" disabled={busy || (mode === 'register' && usernameAvailability.status !== 'available')}>{busy ? 'One moment…' : mode === 'login' ? <>Sign in <span>→</span></> : 'Create my account →'}</button>
          <p className="form-footnote">Your password is stored as a secure hash by the backend.</p>
        </form>
      </section>
    </main>
  )
}

function TripGenerator({ onGenerated }) {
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
          preferences: preferences.trim(), dietary_preferences: dietary.trim(),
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

function ProfileSection({ user, onUpdated }) {
  const [username, setUsername] = useState(user.username)
  const [fullName, setFullName] = useState(user.full_name || '')
  const [currency, setCurrency] = useState(user.preferred_currency || 'INR')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const usernameAvailability = useUsernameAvailability(username, true, user.username)
  const usernameChanged = username !== user.username
  const hasChanges = usernameChanged
    || fullName.trim() !== (user.full_name || '')
    || currency !== (user.preferred_currency || 'INR')

  async function saveProfile(event) {
    event.preventDefault()
    const updatedUsername = username.trim()
    const updatedFullName = fullName.trim()
    setError('')
    setSuccess('')
    if (!updatedUsername || updatedUsername.length > 100) {
      setError('Your name must contain between 1 and 100 characters.')
      return
    }
    if (updatedFullName.length > 150) {
      setError('Your full name must be 150 characters or fewer.')
      return
    }
    if (usernameChanged && usernameAvailability.status !== 'available') {
      setError('Wait for a successful username availability check before saving.')
      return
    }

    setBusy(true)
    try {
      const updates = {
        full_name: updatedFullName || null,
        preferred_currency: currency,
      }
      if (usernameChanged) updates.username = updatedUsername
      const updatedUser = await api('/api/users/me', {
        method: 'PATCH',
        body: JSON.stringify(updates),
      })
      setUsername(updatedUser.username)
      setFullName(updatedUser.full_name || '')
      setCurrency(updatedUser.preferred_currency || 'INR')
      onUpdated(updatedUser)
      setSuccess('Your profile has been saved.')
    } catch (saveError) {
      setError(saveError.message)
    } finally {
      setBusy(false)
    }
  }

  function cancelEdit() {
    setUsername(user.username)
    setFullName(user.full_name || '')
    setCurrency(user.preferred_currency || 'INR')
    setError('')
    setSuccess('')
  }

  const displayName = user.full_name?.trim() || user.username

  return (
    <section className="profile-section" id="profile">
      <div className="section-heading">
        <div><span className="eyebrow">YOUR TRAVELER CARD</span><h2>A little about you</h2><p>Keep your details ready for the journeys ahead.</p></div>
      </div>
      <div className="profile-card">
        <aside className="profile-card-art" aria-label="Your SplitTrip profile card">
          <span className="profile-card-label">SPLITTRIP · PERSONAL JOURNAL</span>
          <span className="profile-avatar-large">{getProfileInitials(user)}</span>
          <span className="profile-card-name">{displayName}</span>
          <span className="profile-card-stamp" aria-hidden="true">✳</span>
          <span className="profile-card-caption">A traveler, always.</span>
        </aside>
        <form className="profile-form" onSubmit={saveProfile}>
          <div className="profile-form-heading"><span className="eyebrow">PROFILE DETAILS</span><h3>Your account</h3></div>
          <label htmlFor="profile-full-name"><span>Full name <span className="label-optional">(optional)</span></span>
            <input
              id="profile-full-name"
              type="text"
              autoComplete="name"
              maxLength={150}
              value={fullName}
              onChange={event => {
                setFullName(event.target.value)
                setError('')
                setSuccess('')
              }}
            />
          </label>
          <label htmlFor="profile-username">Username
            <input
              id="profile-username"
              type="text"
              autoComplete="nickname"
              required
              maxLength={100}
              value={username}
              onChange={event => {
                setUsername(event.target.value)
                setError('')
                setSuccess('')
              }}
              aria-describedby="profile-username-feedback"
            />
            <span id="profile-username-feedback"><UsernameFeedback availability={usernameAvailability} /></span>
          </label>
          <div className="profile-email">
            <span className="eyebrow">EMAIL ADDRESS</span>
            <strong>{user.email}</strong>
            <small>Your email is used to sign in and can’t be changed here.</small>
          </div>
          <label htmlFor="profile-currency">Default currency
            <select
              id="profile-currency"
              value={currency}
              onChange={event => {
                setCurrency(event.target.value)
                setError('')
                setSuccess('')
              }}
            >
              <option value="INR">Indian rupee (INR)</option>
              <option value="USD">US dollar (USD)</option>
              <option value="EUR">Euro (EUR)</option>
              <option value="GBP">British pound (GBP)</option>
            </select>
          </label>
          <p className="form-footnote">Changing this preference won’t alter amounts in existing trips or expenses.</p>
          {error && <p className="notice error" role="alert">{error}</p>}
          {success && <p className="notice success" role="status">{success}</p>}
          <div className="profile-actions">
            <button type="button" className="profile-cancel" onClick={cancelEdit} disabled={busy}>Cancel</button>
            <button
              className="primary-btn"
              disabled={busy || !hasChanges || (usernameChanged && usernameAvailability.status !== 'available')}
            >
              {busy ? 'Saving…' : 'Save changes'}
            </button>
          </div>
        </form>
      </div>
    </section>
  )
}

function PasswordChangeSection() {
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  async function submit(event) {
    event.preventDefault()
    setError('')
    setSuccess('')
    if (newPassword.length < 8) {
      setError('Your new password must be at least 8 characters.')
      return
    }
    if (newPassword !== confirmPassword) {
      setError('New password confirmation does not match.')
      return
    }

    setBusy(true)
    try {
      const result = await api('/api/users/me/password', {
        method: 'POST',
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
          confirm_password: confirmPassword,
        }),
      })
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
      setSuccess(result.message)
    } catch (changeError) {
      setError(changeError.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="password-panel">
      <div className="password-intro">
        <span className="eyebrow">ACCOUNT SECURITY</span>
        <h3>Change password</h3>
        <p>Use your current password to choose a new one. You’ll stay signed in.</p>
      </div>
      <form className="password-form" onSubmit={submit}>
        <label htmlFor="current-password">Current password
          <input
            id="current-password"
            type="password"
            autoComplete="current-password"
            required
            value={currentPassword}
            onChange={event => { setCurrentPassword(event.target.value); setError(''); setSuccess('') }}
          />
        </label>
        <label htmlFor="new-password">New password
          <input
            id="new-password"
            type="password"
            autoComplete="new-password"
            minLength={8}
            required
            value={newPassword}
            onChange={event => { setNewPassword(event.target.value); setError(''); setSuccess('') }}
          />
        </label>
        <label htmlFor="confirm-password">Confirm new password
          <input
            id="confirm-password"
            type="password"
            autoComplete="new-password"
            minLength={8}
            required
            value={confirmPassword}
            onChange={event => { setConfirmPassword(event.target.value); setError(''); setSuccess('') }}
          />
        </label>
        {error && <p className="notice error" role="alert">{error}</p>}
        {success && <p className="notice success" role="status">{success}</p>}
        <div className="password-actions">
          <button className="primary-btn" disabled={busy}>
            {busy ? 'Updating…' : 'Update password'}
          </button>
        </div>
      </form>
    </section>
  )
}

function getProfileInitials(user) {
  const displayName = user.full_name?.trim() || user.username || ''
  const words = displayName.trim().split(/\s+/).filter(Boolean)
  if (!words.length) return 'S'
  return words.length > 1
    ? `${words[0][0]}${words[words.length - 1][0]}`.toUpperCase()
    : words[0][0].toUpperCase()
}

function ProfileMenu({ user, onProfile, onLogout }) {
  const [open, setOpen] = useState(false)
  const menuRef = useRef(null)
  const toggleRef = useRef(null)
  const pointerInteraction = useRef(false)

  useEffect(() => {
    if (!open) return undefined

    function closeOutside(event) {
      if (!menuRef.current?.contains(event.target)) setOpen(false)
    }

    document.addEventListener('pointerdown', closeOutside)
    return () => {
      document.removeEventListener('pointerdown', closeOutside)
    }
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
        ref={toggleRef}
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

function Dashboard({ user, authError, onLogout, onOpenTrip, onUserUpdated, page, navigate }) {
  const [today] = useState(() => localDateString(new Date()))
  const [trips, setTrips] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const pendingSection = useRef(null)
  const isProfilePage = page === 'profile'

  useEffect(() => {
    if (isProfilePage) return
    fetchUserTrips().then(setTrips).catch(err => setError(err.message)).finally(() => setLoading(false))
  }, [user.id, isProfilePage])

  useEffect(() => {
    if (isProfilePage || !pendingSection.current) return
    const section = pendingSection.current
    pendingSection.current = null
    requestAnimationFrame(() => {
      document.getElementById(section)?.scrollIntoView({ behavior: 'smooth' })
    })
  }, [isProfilePage])

  function navigateToSection(event, section) {
    event.preventDefault()
    if (isProfilePage) {
      pendingSection.current = section
      navigate('/dashboard')
    } else {
      document.getElementById(section)?.scrollIntoView({ behavior: 'smooth' })
    }
  }

  async function loadTrips() {
    setLoading(true)
    setError('')
    try { setTrips(await fetchUserTrips()) }
    catch (err) { setError(err.message) }
    finally { setLoading(false) }
  }

  function generated(result) {
    const newTrip = { ...result, id: result.trip_id, description: result.summary, created_at: new Date().toISOString() }
    setTrips(current => [newTrip, ...current])
    onOpenTrip(newTrip)
  }

  const upcoming = trips.filter(trip => trip.start_date && trip.start_date >= today).sort((a, b) => a.start_date.localeCompare(b.start_date))[0]

  return (
    <div className="app-shell" id="top">
      <header className="navbar">
        <Brand />
        <nav aria-label="Main navigation">
          <a className={!isProfilePage ? 'active' : ''} href="#top" onClick={event => navigateToSection(event, 'top')}>My journal</a>
          <a href="#my-trips" onClick={event => navigateToSection(event, 'my-trips')}>My trips</a>
          <a href="#planner" onClick={event => navigateToSection(event, 'planner')}>Plan a trip</a>
        </nav>
        <div className="user-area">
          <ReceivedInvitations onResponded={loadTrips} />
          <ProfileMenu
            key={page}
            user={user}
            onProfile={() => navigate('/profile')}
            onLogout={onLogout}
          />
        </div>
      </header>
      {authError && <p className="notice error" role="alert">{authError}</p>}
      <main className="container">
        {isProfilePage ? <>
          <button className="profile-back text-btn" onClick={() => navigate('/dashboard')}>← Back to journal</button>
          <ProfileSection user={user} onUpdated={onUserUpdated} />
          <PasswordChangeSection />
        </> : <>
          <section className="welcome">
            <div><span className="eyebrow">YOUR LITTLE CORNER OF THE WORLD</span><h1>Welcome back, {user.username?.split(' ')[0] || 'traveller'}<span className="welcome-period">.</span></h1><p>Keep the plans, the people, and the good bits all in one place.</p></div>
            <a className="welcome-cta" href="#planner"><span>＋</span> Create a trip <b>↗</b></a>
          </section>
          {upcoming && <button className="upcoming-strip" onClick={() => onOpenTrip(upcoming)}><span className="upcoming-pin">↗</span><span><small>NEXT UP ON YOUR CALENDAR</small><strong>{upcoming.title}</strong></span><span className="upcoming-date">{displayDate(upcoming.start_date)}</span><span className="upcoming-arrow">↗</span></button>}
          <TripGenerator onGenerated={generated} />
          <section className="recent-trips" id="my-trips">
            <div className="section-heading"><div><span className="eyebrow">COLLECTING PLACES</span><h2>Your travel journal</h2><p>Every trip starts somewhere. Here are the ones you’ve saved.</p></div><button className="text-btn" onClick={loadTrips}>↻ Refresh</button></div>
            {error && <p className="notice error" role="alert">{error}</p>}
            {loading ? <div className="loading-trips"><span className="spinner spinner-dark" /> Finding your trips…</div> : trips.length === 0 ? <div className="empty-state"><span className="empty-compass">⌖</span><div><span className="eyebrow">PAGE ONE</span><h3>Your next story starts here.</h3><p>Plan a trip and it’ll find a home in your journal. No plans yet? That’s a lovely place to start.</p><a className="secondary-btn" href="#planner">Dream up a trip <span>↗</span></a></div></div> : <div className="trip-grid">{trips.map((trip, index) => <button className={`trip-card trip-card-${index % 3}`} key={trip.id} onClick={() => onOpenTrip(trip)}>
              <span className={`trip-art art-${index % 3}`}><span className="trip-art-mark" aria-hidden="true">{['✳','⌁','✦'][index % 3]}</span><span className="trip-art-label">POSTCARD NO. {String(index + 1).padStart(2, '0')}</span><span className="trip-art-location">⌖ {trip.destination || trip.title}</span></span>
              <span className="trip-card-content"><span className="trip-card-top"><span className="trip-label">{trip.status === 'Completed' ? 'A MEMORY' : 'ON THE HORIZON'}</span><span className={`trip-status ${trip.status === 'Upcoming' ? 'status-upcoming' : ''}`}>{trip.status || 'Planned'}</span></span><strong>{trip.title}</strong><span className="trip-description">{trip.description || trip.summary || 'Your itinerary is ready to explore.'}</span><span className="trip-card-meta">{trip.start_date ? displayDate(trip.start_date) : 'Date to be decided'}{trip.traveller_count ? ` · ${trip.traveller_count} ${trip.traveller_count === 1 ? 'traveller' : 'travellers'}` : ''}</span><span className="trip-open">Open trip <span>↗</span></span></span>
            </button>)}</div>}
          </section>
        </>}
      </main>
      <footer><Brand compact /><span>Made for the places that stay with you.</span><span className="footer-year">SPLITTRIP · 2026</span></footer>
    </div>
  )
}

export default function App() {
  const { location, navigate } = useBrowserRouter()
  const [user, setUser] = useState(null)
  const [authLoading, setAuthLoading] = useState(true)
  const [authError, setAuthError] = useState('')

  useEffect(() => {
    let active = true
    api('/api/users/me')
      .then(currentUser => { if (active) setUser(currentUser) })
      .catch(error => {
        if (active && error.status !== 401) setAuthError(error.message)
      })
      .finally(() => { if (active) setAuthLoading(false) })
    return () => { active = false }
  }, [])

  async function logout() {
    setAuthError('')
    try {
      await api('/api/users/logout', { method: 'POST' })
      setUser(null)
      navigate('/dashboard', { replace: true })
    } catch (error) {
      setAuthError(error.message)
    }
  }

  if (authLoading) return <main className="auth-page"><section className="auth-card">Checking your sign-in…</section></main>
  if (authError && !user) return <main className="auth-page"><section className="auth-card"><p className="notice error" role="alert">{authError}</p><button className="primary-btn" onClick={() => window.location.reload()}>Try again</button></section></main>
  if (!user) return <AuthPanel onAuthenticated={setUser} />

  const tripMatch = location.pathname.match(/^\/trips\/(\d+)\/?$/)
  if (tripMatch && Number(tripMatch[1]) > 0) {
    const tripId = Number(tripMatch[1])
    const initialTrip = location.state?.trip && Number(location.state.trip.id) === tripId ? location.state.trip : null
    return <TripWorkspace
      key={tripId}
      tripId={tripId}
      initialTrip={initialTrip}
      user={user}
      authError={authError}
      onDashboard={() => navigate('/dashboard')}
      onLogout={logout}
    />
  }

  if (location.pathname === '/dashboard' || location.pathname === '/' || location.pathname === '/profile') {
    return <Dashboard
      user={user}
      authError={authError}
      onLogout={logout}
      onUserUpdated={setUser}
      onOpenTrip={trip => navigate(`/trips/${trip.id}`, { state: { trip } })}
      page={location.pathname === '/profile' ? 'profile' : 'dashboard'}
      navigate={navigate}
    />
  }

  return <main className="workspace-main"><div className="workspace-state"><div><h1>That page isn’t in your journal.</h1><button className="secondary-btn" onClick={() => navigate('/dashboard')}>Back to dashboard</button></div></div></main>
}

import { useEffect, useRef, useState } from 'react'
import {
  addItineraryItem,
  deleteItineraryItem,
  fetchTripItinerary,
  scheduleItineraryDay,
} from '../api'

const mealBreakNames = new Set(['lunch break', 'dinner break'])
const mealWindows = [[12 * 60 + 30, 13 * 60 + 30], [19 * 60, 20 * 60]]
const isMealBreak = item => mealBreakNames.has(item.activity?.trim().toLowerCase())

function legacyDuration(item) {
  const match = item.notes?.match(/Estimated visit duration:\s*(\d+)\s*minutes\./i)
  return match ? Number(match[1]) : null
}

function itemDuration(item) {
  return item.duration_minutes ?? legacyDuration(item)
}

function defaultActivityTime(items, nextDuration) {
  const activityEnds = items
    .filter(item => !isMealBreak(item) && item.activity_time)
    .map(item => {
      const match = item.activity_time.match(/^(\d{1,2}):(\d{2})/)
      if (!match) return null
      return Number(match[1]) * 60 + Number(match[2]) + (itemDuration(item) ?? 90)
    })
    .filter(end => end !== null)
  let start = activityEnds.length ? Math.max(...activityEnds) + 15 : 9 * 60
  for (const [mealStart, mealEnd] of mealWindows) {
    if (start < mealEnd && start + nextDuration > mealStart) start = mealEnd
  }
  return `${String(Math.floor(start / 60)).padStart(2, '0')}:${String(start % 60).padStart(2, '0')}`
}

export default function TripItinerary({ trip }) {
  const [items, setItems] = useState([])
  const [itemsTripId, setItemsTripId] = useState(null)
  const [settledTripId, setSettledTripId] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [reloadVersion, setReloadVersion] = useState(0)
  const [mutating, setMutating] = useState(false)
  const mutationLock = useRef(false)
  const [addingDay, setAddingDay] = useState(null)
  const [addForm, setAddForm] = useState({ activity: '', notes: '', duration: '90' })
  const [editingDurationId, setEditingDurationId] = useState(null)
  const [durationDraft, setDurationDraft] = useState('')
  const visibleItems = itemsTripId === trip.id ? items : []
  const isLoading = loading || settledTripId !== trip.id
  const lastDay = Math.max(
    1,
    Number(trip.duration_days) || 0,
    ...visibleItems.map(item => Number(item.day_number) || 0),
  )
  const days = Array.from({ length: lastDay }, (_, index) => index + 1)

  useEffect(() => {
    let active = true
    fetchTripItinerary(trip.id)
      .then(result => {
        if (active) {
          setItems(result)
          setItemsTripId(trip.id)
          setError('')
        }
      })
      .catch(err => { if (active) setError(err.message) })
      .finally(() => {
        if (active) {
          setLoading(false)
          setSettledTripId(trip.id)
        }
      })
    return () => { active = false }
  }, [trip.id, reloadVersion])

  async function refreshItems() {
    const result = await fetchTripItinerary(trip.id)
    setItems(result)
  }

  async function mutate(action) {
    if (mutationLock.current) return false
    mutationLock.current = true
    setMutating(true)
    setError('')
    setSuccess('')
    try {
      try {
        await action()
      } catch (err) {
        let message = err.message
        try {
          await refreshItems()
        } catch (refreshError) {
          message = `${message} The latest itinerary could not be loaded: ${refreshError.message}`
        }
        setError(message)
        return false
      }

      setSuccess('Changes saved.')
      try {
        await refreshItems()
        return true
      } catch (err) {
        setError(`Changes were saved, but the latest itinerary could not be loaded: ${err.message}`)
        return true
      }
    } finally {
      mutationLock.current = false
      setMutating(false)
    }
  }

  function openAddForm(day) {
    setAddingDay(day)
    setAddForm({ activity: '', notes: '', duration: '90' })
    setError('')
  }

  async function submitNewActivity(event, day, dayItems) {
    event.preventDefault()
    const activity = addForm.activity.trim()
    const duration = Number(addForm.duration)
    if (!activity || !Number.isInteger(duration) || duration < 1 || duration > 1440) {
      setError('Enter an activity name and a duration between 1 and 1440 minutes.')
      return
    }
    const nextOrder = Math.max(
      dayItems.length - 1,
      ...dayItems.map(item => Number.isInteger(item.sort_order) ? item.sort_order : -1),
    ) + 1
    const saved = await mutate(() => addItineraryItem(trip.id, {
      day_number: day,
      activity,
      activity_time: defaultActivityTime(dayItems, duration),
      notes: addForm.notes.trim() || null,
      duration_minutes: duration,
      sort_order: nextOrder,
    }))
    if (saved) setAddingDay(null)
  }

  async function removeActivity(item) {
    if (mutating || isMealBreak(item)) return
    if (!window.confirm(`Remove "${item.activity}" from this day?`)) return
    await mutate(() => deleteItineraryItem(item.id))
  }

  function openDurationEditor(item) {
    setEditingDurationId(item.id)
    setDurationDraft(itemDuration(item) == null ? '' : String(itemDuration(item)))
    setError('')
  }

  async function saveDuration(event, item, dayItems) {
    event.preventDefault()
    const duration = Number(durationDraft)
    if (!Number.isInteger(duration) || duration < 1 || duration > 1440) {
      setError('Duration must be a whole number between 1 and 1440 minutes.')
      return
    }
    const activityIds = dayItems.filter(dayItem => !isMealBreak(dayItem)).map(dayItem => dayItem.id)
    const durationUpdate = { id: item.id, duration_minutes: duration }
    const updatedNotes = item.notes?.replace(
      /Estimated visit duration:\s*\d+\s*minutes\./i,
      `Estimated visit duration: ${duration} minutes.`,
    )
    if (updatedNotes !== item.notes) durationUpdate.notes = updatedNotes
    const saved = await mutate(() => scheduleItineraryDay(
      trip.id,
      item.day_number,
      activityIds,
      [durationUpdate],
    ))
    if (saved) setEditingDurationId(null)
  }

  async function moveActivity(dayItems, item, direction) {
    if (mutating || isMealBreak(item)) return
    const attractionPositions = dayItems
      .map((dayItem, index) => isMealBreak(dayItem) ? null : index)
      .filter(index => index !== null)
    const currentPosition = attractionPositions.indexOf(dayItems.indexOf(item))
    const targetIndex = attractionPositions[currentPosition + direction]
    if (targetIndex === undefined) return

    const reordered = dayItems.slice()
    const currentIndex = dayItems.indexOf(item)
    ;[reordered[currentIndex], reordered[targetIndex]] = [reordered[targetIndex], reordered[currentIndex]]
    const activityIds = reordered
      .filter(dayItem => !isMealBreak(dayItem))
      .map(dayItem => dayItem.id)
    await mutate(() => scheduleItineraryDay(trip.id, item.day_number, activityIds))
  }

  return (
    <section className="itinerary-content workspace-section-content">
      <div className="workspace-section-heading"><span className="eyebrow">DAY BY DAY</span><h2>Your itinerary</h2><p>The plan for your time in {trip.destination || trip.title}.</p></div>
      {error && <p className="notice error" role="alert">{error}<button className="notice-retry" onClick={() => { setError(''); setSuccess(''); setLoading(true); setReloadVersion(value => value + 1) }}>Try again</button></p>}
      {success && <p className="itinerary-save-feedback" role="status">{success}</p>}
      {isLoading ? <div className="panel-loading"><span className="spinner spinner-dark" /> Gathering your plans…</div> : days.map((day, index) => {
        const activities = visibleItems.filter(item => item.day_number === day)
        const stopCount = activities.filter(item => !isMealBreak(item)).length
        const warnings = [...new Set(activities.flatMap(item => item.schedule_warnings || []))]
        const attractionPositions = activities
          .map((item, activityIndex) => isMealBreak(item) ? null : activityIndex)
          .filter(activityIndex => activityIndex !== null)
        let attractionNumber = 0
        return <section className={`day-block day-tone-${index % 3}`} key={day}>
          <div className="day-heading">
            <span className="day-number">{String(day).padStart(2, '0')}</span>
            <div><span className="eyebrow">A DAY TO REMEMBER</span><h3>Day {day}</h3></div>
            <span className="day-count">{stopCount} {stopCount === 1 ? 'stop' : 'stops'}</span>
            <button type="button" className="itinerary-add-trigger" onClick={() => openAddForm(day)} disabled={mutating}>
              + Add activity
            </button>
          </div>
          {warnings.map(warning => <p className="itinerary-schedule-warning" role="status" key={warning}>{warning}</p>)}
          {activities.length === 0 && <p className="itinerary-day-empty">No activities planned yet. Add one to start this day.</p>}
          {addingDay === day && <form className="itinerary-add-form" onSubmit={event => submitNewActivity(event, day, activities)}>
            <label className="itinerary-field">
              Activity name
              <input autoFocus required maxLength={255} value={addForm.activity} onChange={event => setAddForm(form => ({ ...form, activity: event.target.value }))} placeholder="e.g. Visit the old town" />
            </label>
            <label className="itinerary-field">
              Duration (minutes)
              <input type="number" min="1" max="1440" step="1" required value={addForm.duration} onChange={event => setAddForm(form => ({ ...form, duration: event.target.value }))} />
            </label>
            <label className="itinerary-field itinerary-notes-field">
              Notes <span>optional</span>
              <textarea rows="2" value={addForm.notes} onChange={event => setAddForm(form => ({ ...form, notes: event.target.value }))} placeholder="A detail to remember…" />
            </label>
            <div className="itinerary-form-actions">
              <button type="button" className="itinerary-control" onClick={() => setAddingDay(null)} disabled={mutating}>Cancel</button>
              <button type="submit" className="itinerary-save" disabled={mutating}>{mutating ? 'Saving…' : 'Add to day'}</button>
            </div>
          </form>}
          {activities.map(item => {
            const mealBreak = isMealBreak(item)
            const markerNumber = mealBreak ? null : ++attractionNumber
            const activityPosition = activities.indexOf(item)
            const movablePosition = attractionPositions.indexOf(activityPosition)
            return <article className={mealBreak ? 'activity meal-break' : 'activity'} key={item.id}>
              {!mealBreak && <span className="activity-marker">{String(markerNumber).padStart(2, '0')}</span>}
              <div className="activity-body">
                {item.activity_time && <time>{item.activity_time}</time>}
                <h4>{item.activity}</h4>
                {item.notes && <details className="activity-details">
                  <summary>{mealBreak ? 'Meal break notes' : 'A note for this stop'}</summary>
                  <p>{item.notes}</p>
                </details>}
                {!mealBreak && <div className="activity-editor-row">
                  <span className="activity-duration">
                    {itemDuration(item) == null ? 'Duration not set' : `${itemDuration(item)} min`}
                  </span>
                  {editingDurationId === item.id ? <form className="duration-edit-form" onSubmit={event => saveDuration(event, item, activities)}>
                    <label>
                      <span className="visually-hidden">Duration in minutes for {item.activity}</span>
                      <input type="number" min="1" max="1440" step="1" required placeholder="Minutes" value={durationDraft} onChange={event => setDurationDraft(event.target.value)} />
                    </label>
                    <button type="submit" className="itinerary-control" disabled={mutating}>{mutating ? 'Saving…' : 'Save'}</button>
                    <button type="button" className="itinerary-control" onClick={() => setEditingDurationId(null)} disabled={mutating}>Cancel</button>
                  </form> : <div className="activity-controls">
                    <button type="button" className="itinerary-control" onClick={() => openDurationEditor(item)} disabled={mutating}>Edit duration</button>
                    <button type="button" className="itinerary-control" onClick={() => moveActivity(activities, item, -1)} disabled={mutating || movablePosition <= 0} aria-label={`Move ${item.activity} up`}>↑</button>
                    <button type="button" className="itinerary-control" onClick={() => moveActivity(activities, item, 1)} disabled={mutating || movablePosition === attractionPositions.length - 1} aria-label={`Move ${item.activity} down`}>↓</button>
                    <button type="button" className="itinerary-control itinerary-delete" onClick={() => removeActivity(item)} disabled={mutating}>Remove</button>
                  </div>}
                </div>}
              </div>
            </article>
          })}
        </section>
      })}
    </section>
  )
}

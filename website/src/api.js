const API = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:5000').replace(/\/$/, '')

export async function api(path, options = {}) {
  const response = await fetch(`${API}${path}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
  })
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(payload.error || `Request failed (${response.status})`)
  return payload
}

export const localDateString = date => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`

export const money = amount => `₹${Number(amount || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`
export const displayDate = value => value ? new Date(`${value.slice(0, 10)}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : ''

export async function fetchUserTrips(userId) {
  return api(`/api/trips?user_id=${userId}`)
}

export async function fetchTripExpenses(tripId) {
  const [expenses, balanceResult, settlements, members] = await Promise.all([
    api(`/api/trips/${tripId}/expenses`),
    api(`/api/trips/${tripId}/balances`),
    api(`/api/trips/${tripId}/settlements`),
    api(`/api/trips/${tripId}/members`),
  ])
  return { expenses, balances: balanceResult.balances, settlements, members }
}

export async function fetchTripItinerary(tripId) {
  return api(`/api/trips/${tripId}/itinerary`)
}

export async function addItineraryItem(tripId, item) {
  return api(`/api/trips/${tripId}/itinerary`, {
    method: 'POST',
    body: JSON.stringify(item),
  })
}

export async function updateItineraryItem(itemId, updates) {
  return api(`/api/itinerary/${itemId}`, {
    method: 'PATCH',
    body: JSON.stringify(updates),
  })
}

export async function scheduleItineraryDay(tripId, dayNumber, activityIds, durationUpdates = []) {
  return api(`/api/trips/${tripId}/itinerary/schedule`, {
    method: 'PATCH',
    body: JSON.stringify({
      day_number: dayNumber,
      activity_ids: activityIds,
      duration_updates: durationUpdates,
    }),
  })
}

export async function deleteItineraryItem(itemId) {
  return api(`/api/itinerary/${itemId}`, { method: 'DELETE' })
}

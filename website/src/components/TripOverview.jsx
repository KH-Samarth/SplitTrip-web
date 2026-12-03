import { displayDate, money } from '../api'

export default function TripOverview({ trip }) {
  const destination = trip.destination || trip.title
  const duration = trip.duration_days || trip.days
  const details = [
    trip.start_date && { label: 'WHEN', value: displayDate(trip.start_date) },
    duration && { label: 'HOW LONG', value: `${duration} ${duration === 1 ? 'day' : 'days'}` },
    Number.isInteger(Number(trip.member_count)) && { label: 'THE CREW', value: `${trip.member_count} ${Number(trip.member_count) === 1 ? 'member' : 'members'}${trip.traveller_count ? ` · capacity ${trip.traveller_count}` : ''}` },
    trip.accommodation_type && { label: 'STAY', value: trip.accommodation_type.replaceAll('_', ' ') },
    trip.budget_per_person && { label: 'BUDGET PER PERSON', value: money(trip.budget_per_person) },
    trip.status && { label: 'STATUS', value: trip.status },
  ].filter(Boolean)

  return (
    <section className="workspace-section-content overview-section">
      <div className="overview-intro">
        <span className="eyebrow">THE STORY SO FAR</span>
        <h2>A little about this trip</h2>
        <p>{trip.description || trip.summary || `Your travel plans for ${destination}.`}</p>
      </div>
      {details.length > 0 && <div className="workspace-meta-grid">
        {details.map(detail => <article key={detail.label}><span className="eyebrow">{detail.label}</span><strong>{detail.value}</strong></article>)}
      </div>}
      {trip.planner_stats && <details className="planner-stats workspace-planner-stats"><summary>How the itinerary came together</summary><span>{trip.planner_stats.selected_count} places selected from {trip.planner_stats.candidate_count} candidates</span><span>Estimated attraction cost: {money(trip.planner_stats.estimated_attraction_cost_inr)} per person</span></details>}
      <div className="overview-note"><span className="note-icon">✳</span><div><strong>Made for the moments in between.</strong><p>Keep the plan close, then leave room for the unexpected.</p></div></div>
    </section>
  )
}

import { useEffect, useMemo, useState } from 'react'
import { api, displayDate, fetchTripExpenses, localDateString, money } from '../api'

function ExpenseForm({ trip, members, user, expense, onSave, onCancel }) {
  const [description, setDescription] = useState(expense?.description || '')
  const [amount, setAmount] = useState(expense?.amount || '')
  const [expenseDate, setExpenseDate] = useState(() => expense?.expense_date || localDateString(new Date()))
  const payerName = expense
    ? members.find(member => Number(member.id) === Number(expense.paid_by))?.username || 'Former trip member'
    : user.username
  const [participantIds, setParticipantIds] = useState(() => {
    const currentMemberIds = members.map(member => Number(member.id))
    const initialIds = expense?.participant_ids?.map(Number).filter(id => currentMemberIds.includes(id))
    return initialIds?.length ? initialIds : currentMemberIds
  })
  const [participantsChanged, setParticipantsChanged] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    if (!participantIds.length) {
      setError('Select at least one trip member to share this expense.')
      return
    }
    setBusy(true)
    setError('')
    const body = {
      description: description.trim(),
      amount,
      expense_date: expenseDate,
    }
    if (!expense || participantsChanged) body.participant_ids = participantIds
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
        <label>Paid by<input value={payerName} readOnly /></label>
      </div>
      <label>Expense date<input required type="date" value={expenseDate} onChange={e => setExpenseDate(e.target.value)} /></label>
      <fieldset className="expense-participants">
        <legend>Who should share this expense?</legend>
        <div className="expense-participant-list">
          {members.map(member => <label key={member.id}>
            <input
              type="checkbox"
              checked={participantIds.includes(Number(member.id))}
              onChange={event => {
                const memberId = Number(member.id)
                setParticipantsChanged(true)
                setParticipantIds(current => event.target.checked
                  ? [...current, memberId]
                  : current.filter(id => id !== memberId))
              }}
            />
            <span>{member.username}{Number(member.id) === Number(user.id) ? ' · you' : ''}</span>
          </label>)}
        </div>
      </fieldset>
      <p className="expense-split-mode"><span className="expense-split-radio" aria-hidden="true">●</span><strong>Equal split</strong><span>Divide the amount evenly among selected members.</span></p>
      {error && <p className="notice error" role="alert">{error}</p>}
      <p className="form-footnote">{expense && !participantsChanged ? 'Existing participants are kept unless you change the selection. ' : ''}Selected members’ shares are rounded to the nearest cent, and always add up to the expense total.</p>
      <button className="primary-btn" disabled={busy || !participantIds.length}>{busy ? 'Saving…' : expense ? 'Save changes' : 'Add expense'}</button>
    </form>
  )
}

function SettlementForm({ trip, members, user, onSave, onCancel }) {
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
        body: JSON.stringify({ paid_to: Number(paidTo), amount, note: note.trim() }),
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
        <label>Sender<input value={`${user.username} (you)`} readOnly /></label>
        <label>Who received it?<select required value={paidTo} onChange={e => setPaidTo(e.target.value)}><option value="">Choose a traveller</option>{members.filter(member => Number(member.id) !== Number(user.id)).map(member => <option key={member.id} value={member.id}>{member.username}</option>)}</select></label>
      </div>
      <div className="form-row">
        <label>Amount (₹)<input required type="number" min="0.01" step="0.01" value={amount} onChange={e => setAmount(e.target.value)} placeholder="0.00" /></label>
        <label>Note <span className="label-optional">(optional)</span><input maxLength={255} value={note} onChange={e => setNote(e.target.value)} placeholder="Thanks for covering dinner" /></label>
      </div>
      {error && <p className="notice error" role="alert">{error}</p>}
      <button className="primary-btn" disabled={busy || !paidTo}>{busy ? 'Saving…' : 'Record settlement'}</button>
    </form>
  )
}

export default function TripExpenses({ trip, user }) {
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
    if (!window.confirm('Delete this expense and its split records?')) return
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
    setSplitDetails({})
    await loadData()
  }

  async function editExpense(expense) {
    setError('')
    setBusyExpense(expense.id)
    try {
      const splits = await api(`/api/expenses/${expense.id}/splits`)
      setSplitDetails(current => ({ ...current, [expense.id]: splits }))
      setFormMode('')
      setEditingExpense({
        ...expense,
        participant_ids: splits.map(split => Number(split.user_id)),
      })
    } catch (err) {
      setError(err.message)
    } finally {
      setBusyExpense(null)
    }
  }

  if (loading) return <div className="panel-loading"><span className="spinner spinner-dark" /> Gathering the shared tab…</div>

  return (
    <section className="expenses-panel workspace-section-content">
      <div className="expense-overview">
        <div className="expense-total"><span className="eyebrow eyebrow-light">THE WHOLE TRIP</span><small>Total shared spend</small><strong>{money(totalSpent)}</strong><span>{data.expenses.length} {data.expenses.length === 1 ? 'expense' : 'expenses'} · equal shares</span></div>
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
              <span className="expense-icon">↗</span><span className="expense-title"><strong>{expense.description}</strong><small>Paid by {payer?.username || 'a traveller'} · {displayDate(expense.expense_date || expense.created_at?.slice(0, 10))}</small></span><strong className="expense-amount">{money(expense.amount)}</strong><span className="expense-chevron">{expandedExpense === expense.id ? '−' : '+'}</span>
            </button>
            <div className="expense-actions"><button disabled={busyExpense === expense.id} onClick={() => editExpense(expense)}>{busyExpense === expense.id ? 'Loading…' : 'Edit'}</button><button disabled={busyExpense === expense.id} onClick={() => deleteExpense(expense.id)}>{busyExpense === expense.id ? 'Removing…' : 'Remove'}</button></div>
            {expandedExpense === expense.id && <div className="split-details"><span className="split-caption">EQUAL SHARE · {splitDetails[expense.id]?.length || data.members.length} PEOPLE</span>{splitDetails[expense.id] ? splitDetails[expense.id].map(split => <div className="split-row" key={split.id}><span>{split.username}{split.user_id === expense.paid_by ? ' · paid' : ''}</span><strong>{money(split.owed_amount)}</strong></div>) : <span className="split-loading">Loading split…</span>}</div>}
          </article>
        })}</div> : <div className="expense-empty"><span>✳</span><strong>No shared expenses yet</strong><p>Add the first one when the trip tab starts.</p></div>}
      </section>
      <section className="settlement-section">
        <div className="subsection-heading expense-list-heading"><div><span className="eyebrow">ALL CAUGHT UP</span><h3>Settlements</h3></div><button className="secondary-btn secondary-btn-soft" onClick={() => setFormMode(formMode === 'settlement' ? '' : 'settlement')}>＋ Record payment</button></div>
        {formMode === 'settlement' && <SettlementForm trip={trip} members={data.members} user={user} onSave={saved} onCancel={() => setFormMode('')} />}
        {data.settlements.length ? <div className="settlement-list">{data.settlements.map(item => <article className="settlement-item" key={item.id}><span className="settlement-check">✓</span><div><strong>{item.paid_by_username} paid {item.paid_to_username}</strong><small>{item.note || 'Trip settlement'} · {displayDate(item.created_at?.slice(0, 10))}</small></div><b>{money(item.amount)}</b></article>)}</div> : <p className="empty-inline">Payments you record will show up here.</p>}
      </section>
      <p className="expense-disclaimer">Each expense is split equally among its selected trip members. Balances reflect stored expense shares and recorded settlements.</p>
    </section>
  )
}

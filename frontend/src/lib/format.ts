export const REASON_META: Record<
  string,
  { label: string; short: string; barColor: string; pillClass: string }
> = {
  CUSTOMER_NOT_REACHABLE: {
    label: 'Customer Not Reachable',
    short: 'Not Reachable',
    barColor: 'bg-slate-700',
    pillClass: 'border-slate-200 bg-slate-50 text-slate-700',
  },
  ADDRESS_ISSUE: {
    label: 'Address / Pincode Issue',
    short: 'Address Issue',
    barColor: 'bg-amber-600',
    pillClass: 'border-amber-200 bg-amber-50 text-amber-800',
  },
  COD_NOT_READY: {
    label: 'COD Cash Not Ready',
    short: 'COD Not Ready',
    barColor: 'bg-sky-700',
    pillClass: 'border-sky-200 bg-sky-50 text-sky-800',
  },
  FUTURE_DELIVERY_REQUESTED: {
    label: 'Future Delivery Requested',
    short: 'Future Slot',
    barColor: 'bg-teal-700',
    pillClass: 'border-teal-200 bg-teal-50 text-teal-800',
  },
  CUSTOMER_REFUSED: {
    label: 'Customer Refused',
    short: 'Refused',
    barColor: 'bg-rose-600',
    pillClass: 'border-rose-200 bg-rose-50 text-rose-700',
  },
}

export const OUTCOME_LABELS: Record<string, string> = {
  reattempt_scheduled: 'Reattempt Scheduled',
  address_updated: 'Address Updated',
  prepaid_pending: 'Prepaid Link Sent',
  rto_confirmed: 'RTO Confirmed',
  opt_out: 'Opted Out (STOP)',
  close_politely: 'Closed Politely',
  no_promise: 'Policy Declined',
  redirect: 'Redirected',
  no_reply_escalated: 'Escalated (No Reply)',
}

export function statePillMeta(state: string, humanTakeover = false): {
  label: string
  dot: string
  classes: string
} {
  if (humanTakeover || state === 'HUMAN_TAKEOVER') {
    return {
      label: 'Human Takeover',
      dot: 'bg-amber-500',
      classes: 'border-amber-200 bg-amber-50 text-amber-800',
    }
  }
  switch (state) {
    case 'RESOLVED':
    case 'REATTEMPT_SCHEDULED':
    case 'DELIVERED':
      return {
        label: state === 'RESOLVED' ? 'Resolved' : state.replace(/_/g, ' '),
        dot: 'bg-emerald-500',
        classes: 'border-emerald-200 bg-emerald-50 text-emerald-800',
      }
    case 'OPTED_OUT':
    case 'RTO_CONFIRMED':
      return {
        label: state === 'OPTED_OUT' ? 'Opted Out' : 'RTO Confirmed',
        dot: 'bg-rose-500',
        classes: 'border-rose-200 bg-rose-50 text-rose-700',
      }
    case 'ESCALATED_OPS':
    case 'AWAITING_PINCODE_CORRECTION':
      return {
        label: state === 'ESCALATED_OPS' ? 'Escalated' : 'Fix Pincode',
        dot: 'bg-orange-500',
        classes: 'border-orange-200 bg-orange-50 text-orange-800',
      }
    case 'AWAITING_CONFIRMATION':
    case 'AWAITING_SLOT':
    case 'AWAITING_ADDRESS_DETAILS':
      return {
        label: state.replace(/^AWAITING_/, 'Awaiting ').toLowerCase(),
        dot: 'bg-teal-500',
        classes: 'border-teal-200 bg-teal-50 text-teal-800',
      }
    case 'AWAITING_RESPONSE':
    case 'REMINDER_SENT':
      return {
        label: state === 'REMINDER_SENT' ? 'Reminder Sent' : 'Awaiting Reply',
        dot: 'bg-sky-500',
        classes: 'border-sky-200 bg-sky-50 text-sky-800',
      }
    case 'CLOSED_POLITELY':
      return {
        label: 'Closed Politely',
        dot: 'bg-slate-400',
        classes: 'border-slate-200 bg-slate-100 text-slate-700',
      }
    case 'PREPAID_PENDING':
      return {
        label: 'Prepaid Pending',
        dot: 'bg-sky-500',
        classes: 'border-sky-200 bg-sky-50 text-sky-800',
      }
    default:
      return {
        label: state === 'UNCONTACTED' ? 'Uncontacted' : state.replace(/_/g, ' '),
        dot: 'bg-slate-300',
        classes: 'border-slate-200 bg-white text-slate-600',
      }
  }
}

export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return d.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function fmtShortTime(iso?: string | null): string {
  if (!iso) return ''
  return new Date(iso).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })
}

export function fmtInr(value: number | null | undefined, digits = 0): string {
  if (value == null || Number.isNaN(value)) return '—'
  return `₹${value.toLocaleString('en-IN', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`
}

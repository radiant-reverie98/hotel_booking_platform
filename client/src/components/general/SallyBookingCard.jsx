import { Link } from 'react-router-dom'
import { ArrowRight, CalendarDays, Hotel, MapPin, BedDouble, Users, ShieldCheck } from 'lucide-react'

const money = (value,currency='INR') => {
  try { return new Intl.NumberFormat('en-IN',{style:'currency',currency,maximumFractionDigits:2}).format(Number(value)) }
  catch { return String(value) }
}
const day = value => {
  if (!value) return '—'
  return new Date(value+'T12:00:00').toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric'})
}
const methodLabel = method => method==='razorpay_test'?'Razorpay test checkout':method==='pay_at_property'?'Pay at property':null
const statusLabel = status => ({pending:'Awaiting payment',confirmed:'Confirmed',cancelled:'Cancelled',expired:'Expired'})[status]||'Status unavailable'

// Links are constructed from trusted API attachment data, not assistant prose.
function reservePath(quote) {
  if (!quote.checkout_path || !Number.isInteger(quote.hotel_id) || !Number.isInteger(quote.room_type_id)) return null
  return '/reserve/'+quote.hotel_id+'?'+new URLSearchParams({
    room_type_id:quote.room_type_id,check_in:quote.check_in,check_out:quote.check_out,
    rooms:quote.rooms,guests:quote.guests,quoted_subtotal:quote.subtotal
  }).toString()
}

function QuoteCard({ quote, compact=false }) {
  const path=reservePath(quote)
  const methods=(quote.payment_methods||[]).map(methodLabel).filter(Boolean)
  return <article className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
    {!compact&&<div className="relative h-28 bg-slate-100 grid place-items-center text-slate-400 overflow-hidden">
      <Hotel size={28}/>
      {quote.photo&&<img src={quote.photo} alt={quote.hotel} className="absolute inset-0 h-full w-full object-cover" onError={e=>{e.currentTarget.hidden=true}} loading="lazy"/>}
      <span className="absolute left-3 top-3 rounded-md bg-white/95 px-2 py-1 text-xs font-semibold text-slate-800">Stay quote</span>
    </div>}
    <div className="p-4 space-y-3">
      <div><h3 className="text-base font-bold text-slate-900">{compact?quote.room:quote.hotel}</h3><p className="mt-1 flex gap-1.5 items-center text-xs text-slate-500"><MapPin size={13}/>{compact?quote.hotel:quote.city}{quote.is_demo?' · Test property':''}</p></div>
      {!compact&&<p className="text-sm text-slate-700 flex items-center gap-2"><BedDouble size={16} className="text-slate-400"/>{quote.room}</p>}
      <div className="grid grid-cols-2 gap-3 rounded-xl bg-slate-50 p-3 text-xs">
        <div><div className="flex items-center gap-1 text-slate-500"><CalendarDays size={13}/> Check-in</div><div className="font-semibold text-slate-800 mt-1">{day(quote.check_in)}</div></div>
        <div><div className="flex items-center gap-1 text-slate-500"><CalendarDays size={13}/> Check-out</div><div className="font-semibold text-slate-800 mt-1">{day(quote.check_out)}</div></div>
        <div className="col-span-2 flex items-center gap-2 text-slate-600"><Users size={14}/>{quote.guests} guests · {quote.rooms} {quote.rooms===1?'room':'rooms'} · {quote.nights} {quote.nights===1?'night':'nights'}</div>
      </div>
      <div className="flex items-end justify-between gap-2"><div><div className="text-xs text-slate-500">Room subtotal</div><div className="mt-1 text-2xl font-bold tracking-tight text-slate-900">{money(quote.subtotal,quote.currency)}</div></div><div className="text-right text-xs text-slate-500">{money(quote.average_nightly,quote.currency)} / night<br/>All selected rooms</div></div>
      {methods.length>0&&<p className="flex gap-2 items-center text-xs text-slate-600"><ShieldCheck size={15} className="shrink-0 text-emerald-600"/>{methods.join(' · ')}</p>}
      {quote.is_demo&&<p className="text-xs text-amber-800 bg-amber-50 rounded-lg px-3 py-2">Test reservation only. No real accommodation or charge.</p>}
      {path?<Link to={path} className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#007ACC] px-4 py-3 text-sm font-semibold text-white hover:bg-[#0065a8]">Review & reserve <ArrowRight size={16}/></Link>:<p className="rounded-lg bg-slate-100 p-2 text-xs text-slate-600">Online reservation is unavailable for this room.</p>}
      <p className="text-xs text-slate-500">No room held or payment taken. Availability and price are rechecked before you confirm.</p>
    </div>
  </article>
}

function ReservationCard({ booking }) {
  const href=/^\/checkout\/\d+$/.test(booking.detail_path||'')?booking.detail_path:null
  return <article className="rounded-xl border border-slate-200 bg-white p-4 space-y-2">
    <div className="flex justify-between gap-2 items-start"><div><p className="text-xs text-slate-500">{booking.reference}{booking.is_demo?" · Test reservation":""}</p><h3 className="font-semibold text-slate-900">{booking.hotel}</h3></div><span className={'shrink-0 rounded-full px-2 py-1 text-xs font-medium '+(booking.status==='confirmed'?'bg-emerald-50 text-emerald-700':'bg-slate-100 text-slate-600')}>{statusLabel(booking.status)}</span></div>
    <p className="text-xs text-slate-600">{booking.room} · {booking.guests} guests · {booking.rooms} room(s)</p>
    <p className="text-xs text-slate-600">{day(booking.check_in)} – {day(booking.check_out)}</p>
    <div className="flex justify-between items-center mt-1"><strong>{money(booking.subtotal,booking.currency)}</strong>{booking.payment_status&&<span className="text-xs text-slate-500">Payment: {booking.payment_status.replaceAll('_',' ')}</span>}</div>
    {href&&<Link to={href} className="inline-flex items-center gap-1 text-sm font-semibold text-[#007ACC]">View reservation <ArrowRight size={14}/></Link>}
  </article>
}

export default function SallyBookingCard({ attachment }) {
  if(!attachment) return null
  if(attachment.kind==='checkout_quote'&&attachment.quote) return <QuoteCard quote={attachment.quote}/>
  if(attachment.kind==='room_options'&&Array.isArray(attachment.options))return <div className="space-y-3">{attachment.options.map(q=><QuoteCard key={q.room_type_id} quote={q} compact/>)}</div>
  if((attachment.kind==='booking_history'||attachment.kind==='booking_status')&&Array.isArray(attachment.bookings))return <div className="space-y-2">{attachment.bookings.map(b=><ReservationCard key={b.reference} booking={b}/>)}</div>
  return null
}

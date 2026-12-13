import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuthState } from '../../auth/authContext'
import { request } from '../../api/backend'

const base = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')
const fmt = (value, currency) => new Intl.NumberFormat('en-IN', { style:'currency', currency }).format(Number(value))
const localDate = () => { const d=new Date(); return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-') }
function plusDays(day,n) { const d=new Date(day+'T12:00:00Z'); d.setUTCDate(d.getUTCDate()+n); return d.toISOString().slice(0,10) }

export function BookingHistory({ partner=false }) {
  const { getToken, isSignedIn } = useAuthState()
  const [rows,setRows]=useState([])
  const [error,setError]=useState('')
  const [loading,setLoading]=useState(true)
  const [refresh,setRefresh]=useState(0)
  useEffect(()=>{
    if(!isSignedIn || !getToken) return
    let active=true
    request(getToken,partner?'/api/partner/bookings':'/api/bookings').then(data=>{if(active){setRows(data);setLoading(false);setError('')}}).catch(e=>{if(active){setLoading(false);setError(e.message)}})
    const timer=setTimeout(()=>{if(active)setRefresh(n=>n+1)},30000)
    return()=>{active=false;clearTimeout(timer)}
  },[getToken,isSignedIn,partner,refresh])
  async function cancel(id) {
    try { const b=await request(getToken,'/api/bookings/'+id+'/cancel',{method:'POST'});setRows(old=>old.map(r=>r.id===id?b:r)) }
    catch(e){setError(e.message)}
  }
  if(!isSignedIn)return <Link to="/login" className="text-[#007ACC]">Sign in to see reservations</Link>
  return <div className="space-y-3"><h3 className="font-bold text-lg">{partner?'Guest reservations':'Your reservations'}</h3>{error&&<p role="alert" className="text-red-700">{error}</p>}{loading?<p>Loading reservations…</p>:!rows.length?<p className="text-slate-500">No reservations yet.</p>:rows.map(b=><div key={b.id} className="border rounded-xl p-4 bg-white"><div className="flex justify-between gap-2"><strong>{b.hotel}</strong><span className="capitalize text-sm">{b.status==='pending'?'Awaiting payment':b.status}</span></div><p className="text-sm text-slate-500">{b.reference} · {b.room} · {b.check_in} to {b.check_out}</p>{partner&&b.guest_name&&<p className="text-sm text-slate-700">{b.guest_name} · {b.guest_email} · {b.guest_phone}</p>}<p className="text-sm">{b.rooms} room(s) · {b.guests} guests · {fmt(b.subtotal,b.currency)} subtotal</p>{b.payment_method==='razorpay_test'&&<div className="flex gap-4 mt-2 text-sm"><span className="text-slate-600">Razorpay test{b.payment_status==='captured'?' · verified':b.payment_status==='refund_required'?' · needs review':''}</span>{!partner&&<Link className="text-[#007ACC]" to={'/checkout/'+b.id}>Payment details</Link>}</div>}{b.status==='confirmed'&&b.payment_method==='pay_at_property'&&<div className="flex gap-4 mt-2"><span className="text-sm text-emerald-700">Pay at property</span>{!partner&&<><Link to={'/checkout/'+b.id} className="text-sm text-[#007ACC]">Booking details</Link>{b.check_in>localDate()&&<button className="text-sm text-red-700" onClick={()=>cancel(b.id)}>Cancel booking</button>}</>}</div>}{b.status==='pending'&&<><p className="text-xs mt-1">Complete payment by {new Date(b.expires_at).toLocaleString()}</p>{!partner&&<div className="flex gap-4 mt-2"><Link className="text-[#007ACC] font-medium text-sm" to={'/checkout/'+b.id}>View reservation</Link><button className="text-red-700 font-medium text-sm" onClick={()=>cancel(b.id)}>Cancel reservation</button></div>}</>}</div>)}</div>
}

export default function BookingPanel({ hotel, guests, nights }) {
  const { getToken,isSignedIn }=useAuthState()
  const navigate=useNavigate()
  const [params]=useSearchParams()
  const [stay,setStay]=useState(()=>({room_type_id:hotel?.rooms.find(r=>String(r.id)===params.get('room_type_id')||r.name===hotel.room)?.id||hotel?.rooms[0]?.id||'',check_in:params.get('check_in')||localDate(),check_out:params.get('check_out')||plusDays(localDate(),nights),rooms:Number(params.get('rooms'))||1,guests:Number(params.get('guests'))||guests}))
  const [result,setResult]=useState(null)
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const [attempt,setAttempt]=useState(0)
  const key=JSON.stringify(stay)
  useEffect(()=>{
    if(!hotel || !stay.room_type_id || !stay.check_in || !stay.check_out || stay.check_out<=stay.check_in || stay.guests<1 || stay.rooms<1)return
    const controller=new AbortController()
    const timer=setTimeout(async()=>{
      try{
        const r=await fetch(base+'/api/bookings/quote',{method:'POST',headers:{'Content-Type':'application/json'},body:key,signal:controller.signal})
        const d=await r.json()
        if(!r.ok)throw new Error(typeof d.detail==='string'?d.detail:'Choose valid dates and guests.')
        if(!controller.signal.aborted)setResult({key,quote:d})
      }catch(e){if(!controller.signal.aborted)setResult({key,error:e.message})}
    },250)
    return()=>{clearTimeout(timer);controller.abort()}
  },[attempt,key,hotel,stay.room_type_id,stay.check_in,stay.check_out,stay.guests,stay.rooms])
  const current=result?.key===key?result:null
  const quote=current?.quote
  function change(k,v){setStay(old=>({...old,[k]:v}));setError('')}
  async function book(e){
    e.preventDefault()
    if(!quote||busy)return
    if(!isSignedIn){navigate('/login?'+new URLSearchParams({intent:'booking',hotel:hotel.id,city:hotel.city,...stay}).toString());return}
    setBusy(true);setError('')
    try{
      const b=await request(getToken,'/api/bookings',{method:'POST',body:JSON.stringify({...stay,expected_subtotal:quote.subtotal})})
      navigate('/checkout/'+b.id)
    }catch(e){setError(e.message);setResult(null);setAttempt(n=>n+1)}
    finally{setBusy(false)}
  }
  const field='w-full border border-slate-200 rounded-xl p-3 mt-1 bg-white focus:outline-[#007ACC]'
  return <div className="space-y-8">{hotel&&<form onSubmit={book} className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(260px,0.7fr)]">
    <section className="rounded-2xl border border-slate-200 bg-white overflow-hidden">
      {hotel.photos?.[0]&&<img src={hotel.photos[0]} alt={hotel.name} className="h-48 w-full object-cover" onError={e=>{e.currentTarget.hidden=true}}/>}
      <div className="p-5 sm:p-6"><p className="text-sm text-slate-500">{hotel.city} · {hotel.property_type}</p><h2 className="text-2xl font-bold mt-1">{hotel.name}</h2><p className="text-sm text-slate-600 mt-2">{hotel.description}</p>
      <h3 className="font-semibold mt-6 mb-3">Your stay</h3>
      <div className="grid sm:grid-cols-2 gap-4">
        <label className="text-sm font-medium sm:col-span-2">Room type<select className={field} disabled={busy} value={stay.room_type_id} onChange={e=>change('room_type_id',Number(e.target.value))}>{hotel.rooms.map(r=><option key={r.id} value={r.id}>{r.name} · {r.capacity} guests per room</option>)}</select></label>
        <label className="text-sm font-medium">Check-in<input className={field} disabled={busy} type="date" required min={localDate()} value={stay.check_in} onChange={e=>change('check_in',e.target.value)}/></label>
        <label className="text-sm font-medium">Check-out<input className={field} disabled={busy} type="date" required min={stay.check_in?plusDays(stay.check_in,1):localDate()} value={stay.check_out} onChange={e=>change('check_out',e.target.value)}/></label>
        <label className="text-sm font-medium">Rooms<input className={field} disabled={busy} type="number" min="1" max="10" required value={stay.rooms} onChange={e=>change('rooms',Number(e.target.value))}/></label>
        <label className="text-sm font-medium">Guests<input className={field} disabled={busy} type="number" min="1" max="50" required value={stay.guests} onChange={e=>change('guests',Number(e.target.value))}/></label>
      </div><div className="mt-6 border-t pt-4"><h3 className="font-semibold text-sm">Cancellation policy</h3><p className="text-sm text-slate-600 mt-1">{hotel.cancellation_policy}</p></div></div>
    </section>
    <aside className="rounded-2xl border border-slate-200 bg-white p-5 self-start space-y-4">
      <h3 className="font-bold text-lg">Price summary</h3>
      {!current&&<p role="status" className="text-sm text-slate-500">{stay.check_out<=stay.check_in?'Choose your travel dates.':'Checking your stay…'}</p>}
      {current?.error&&<p role="alert" className="text-sm text-red-700">{current.error}</p>}
      {quote&&<><p className="text-sm text-emerald-700 font-medium">Available for your dates</p><div className="space-y-2">{quote.nightly_rates.map(r=><div key={r.date} className="flex justify-between text-sm"><span>{r.date}</span><span>{fmt(Number(r.rate)*stay.rooms,quote.currency)}</span></div>)}</div><div className="border-t pt-3 flex justify-between items-center"><span className="font-medium">Room subtotal</span><strong className="text-xl">{fmt(quote.subtotal,quote.currency)}</strong></div><p className="text-xs text-slate-500">Taxes and final payment amount are not yet available.</p></>}
      {error&&<p role="alert" className="text-red-700 text-sm">{error}</p>}
      <button disabled={busy||!quote} className="w-full py-3 rounded-xl bg-[#007ACC] font-semibold text-white disabled:opacity-50">{busy?'Preparing checkout…':'Book now'}</button>
      <p className="text-xs text-slate-500 text-center">No payment is collected at this step.</p>
    </aside>
  </form>}<BookingHistory/></div>
}

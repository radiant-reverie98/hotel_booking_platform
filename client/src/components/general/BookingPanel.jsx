import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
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
  return <div className="space-y-3"><h3 className="font-bold text-lg">{partner?'Guest reservations':'Your reservations'}</h3>{error&&<p role="alert" className="text-red-700">{error}</p>}{loading?<p>Loading reservations…</p>:!rows.length?<p className="text-slate-500">No reservations yet.</p>:rows.map(b=><div key={b.id} className="border rounded-xl p-4 bg-white"><div className="flex justify-between gap-2"><strong>{b.hotel}</strong><span className="capitalize text-sm">{b.status==='pending'?'Room held':b.status}</span></div><p className="text-sm text-slate-500">{b.reference} · {b.room} · {b.check_in} to {b.check_out}</p><p className="text-sm">{b.rooms} room(s) · {b.guests} guests · {fmt(b.subtotal,b.currency)} subtotal</p>{b.status==='pending'&&<><p className="text-xs mt-1">Hold expires {new Date(b.expires_at).toLocaleString()}</p>{!partner&&<button className="text-red-700 font-medium text-sm mt-2" onClick={()=>cancel(b.id)}>Cancel hold</button>}</>}</div>)}</div>
}

export default function BookingPanel({ hotel, guests, nights }) {
  const { getToken,isSignedIn }=useAuthState()
  const [stay,setStay]=useState({room_type_id:hotel?.rooms[0]?.id||'',check_in:localDate(),check_out:plusDays(localDate(),nights),rooms:1,guests})
  const [quote,setQuote]=useState(null)
  const [held,setHeld]=useState(null)
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const [version,setVersion]=useState(0)
  const [clock,setClock]=useState(() => Date.now())
  useEffect(()=>{const timer=setInterval(()=>setClock(Date.now()),1000);return()=>clearInterval(timer)},[])
  const remaining=held?Math.max(0,Math.ceil((Date.parse(held.expires_at)-clock)/1000)):0
  function change(key,value){setStay(old=>({...old,[key]:value}));setQuote(null);setHeld(null);setError('')}
  async function getQuote(e){e.preventDefault();setBusy(true);setError('');setQuote(null);try{const r=await fetch(base+'/api/bookings/quote',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(stay)});const d=await r.json();if(!r.ok)throw new Error(typeof d.detail==='string'?d.detail:'Check your stay details');setQuote(d)}catch(e){setError(e.message)}finally{setBusy(false)}}
  async function hold(){setBusy(true);setError('');try{const b=await request(getToken,'/api/bookings',{method:'POST',body:JSON.stringify({...stay,expected_subtotal:quote.subtotal})});setHeld(b);setVersion(v=>v+1)}catch(e){setError(e.message);setQuote(null)}finally{setBusy(false)}}
  const field='w-full border rounded-lg p-2 mt-1 bg-white'
  return <div className="space-y-6">
    {hotel&&<div className="bg-white border rounded-2xl p-5 space-y-4"><h2 className="font-bold text-xl">{hotel.name}</h2><form onSubmit={getQuote} className="grid sm:grid-cols-2 gap-3">
    <label className="text-sm">Room type<select className={field} value={stay.room_type_id} onChange={e=>change('room_type_id',Number(e.target.value))}>{hotel.rooms.map(r=><option key={r.id} value={r.id}>{r.name} · {r.capacity} guests/room</option>)}</select></label>
    <label className="text-sm">Rooms<input className={field} type="number" min="1" max="10" required value={stay.rooms} onChange={e=>change('rooms',Number(e.target.value))}/></label>
    <label className="text-sm">Check-in<input className={field} type="date" required min={localDate()} value={stay.check_in} onChange={e=>change('check_in',e.target.value)}/></label>
    <label className="text-sm">Check-out<input className={field} type="date" required min={stay.check_in?plusDays(stay.check_in,1):localDate()} value={stay.check_out} onChange={e=>change('check_out',e.target.value)}/></label>
    <label className="text-sm">Guests<input className={field} type="number" min="1" max="50" required value={stay.guests} onChange={e=>change('guests',Number(e.target.value))}/></label>
    <button disabled={busy} className="self-end bg-[#007ACC] text-white rounded-lg p-2.5 font-semibold disabled:opacity-50">{busy?'Checking…':'Check availability'}</button></form>
    {error&&<p role="alert" className="text-red-700">{error}</p>}
    {quote&&<div className="border-t pt-4"><p className="text-sm">{quote.available_rooms} rooms available · {quote.nights} nights</p>{quote.nightly_rates.map(r=><div key={r.date} className="flex justify-between text-sm my-1"><span>{r.date}</span><span>{fmt(r.rate,quote.currency)} / room</span></div>)}<p className="font-bold text-2xl mt-3">{fmt(quote.subtotal,quote.currency)} <span className="text-sm font-normal">subtotal</span></p><p className="text-xs text-slate-500">Taxes and payments are not configured yet.</p>{held&&remaining>0?<p className="mt-3 text-emerald-700 font-semibold">{held.reference} held for {Math.floor(remaining/60)}:{String(remaining%60).padStart(2,'0')}. No payment collected.</p>:isSignedIn?<button disabled={busy} onClick={hold} className="mt-3 rounded-lg bg-[#007ACC] text-white px-4 py-2 font-semibold">Hold room for 10 minutes</button>:<Link to="/login" className="block mt-3 text-[#007ACC] font-semibold">Sign in to reserve</Link>}</div>}
    </div>}
    <BookingHistory key={version}/>
  </div>
}

import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, CalendarDays, Hotel, Users, CreditCard, ShieldCheck } from 'lucide-react'
import { useAuthState } from '../auth/authContext'
import { request } from '../api/backend'
import { loadRazorpay } from '../api/razorpay'

export default function CheckoutPage(){
  const {id}=useParams()
  const {getToken,isSignedIn,isLoaded,configured,user}=useAuthState()
  const [booking,setBooking]=useState(null)
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  useEffect(()=>{
    if(!isSignedIn||!getToken)return
    let active=true
    async function load(){try{const b=await request(getToken,'/api/bookings/'+id);if(active)setBooking(b)}catch(e){if(active)setError(e.message)}}
    load()
    const timer=setInterval(load,15000)
    return()=>{active=false;clearInterval(timer)}
  },[id,getToken,isSignedIn])
  async function cancel(){setBusy(true);try{setBooking(await request(getToken,'/api/bookings/'+id+'/cancel',{method:'POST'}))}catch(e){setError(e.message)}finally{setBusy(false)}}
  async function reconcile(){
    setBusy(true);setError('')
    try{setBooking(await request(getToken,'/api/payments/'+id+'/reconcile',{method:'POST'}))}
    catch(e){setError(e.message)}finally{setBusy(false)}
  }
  async function pay(){
    setBusy(true);setError('')
    try{
      const Razorpay=await loadRazorpay()
      const order=await request(getToken,'/api/payments/'+id+'/order',{method:'POST'})
      const gateway=new Razorpay({key:order.key_id,amount:order.amount,currency:order.currency,order_id:order.order_id,
        name:'CheckInn',description:'Test booking '+booking.reference,
        theme:{color:'#007ACC'},
        handler:async response=>{try{setBooking(await request(getToken,'/api/payments/'+id+'/verify',{method:'POST',body:JSON.stringify(response)}))}catch(e){setError(e.message+' Use Check payment status if the payment went through.')}finally{setBusy(false)}},
        modal:{ondismiss:()=>setBusy(false)}
      })
      gateway.on('payment.failed',()=>{setError('Payment failed. You can retry or check the payment status.');setBusy(false)})
      gateway.open()
    }catch(e){setError(e.message);setBusy(false)}
  }
  const test=booking?.payment_method==='razorpay_test'
  const amount=booking?new Intl.NumberFormat('en-IN',{style:'currency',currency:booking.currency}).format(Number(booking.subtotal)):''
  return <main className="min-h-screen bg-slate-50 text-slate-900">
    <header className="bg-white border-b px-5 py-5"><div className="max-w-6xl mx-auto flex justify-between items-center"><Link to="/" className="flex items-center gap-2 font-bold text-xl"><Hotel className="text-[#007ACC]"/>CheckInn</Link><Link to="/trips" className="flex items-center gap-2 text-sm text-slate-600"><ArrowLeft size={16}/>My trips</Link></div></header>
    <div className="max-w-5xl mx-auto px-5 py-10"><h1 className="text-3xl font-bold tracking-tight">{booking?.status==='confirmed'?'Booking confirmed':'Your booking'}</h1><p className="mt-2 text-slate-500">Review your reservation details.</p>
      {configured&&!isLoaded?<p className="mt-8">Loading…</p>:!isSignedIn?<Link className="mt-8 block text-[#007ACC] font-semibold" to="/login?intent=booking">Sign in to continue</Link>:!booking?<p role={error?'alert':'status'} className="mt-8">{error||'Loading your booking…'}</p>:<div className="grid lg:grid-cols-[1fr_360px] gap-6 mt-8">
        <div className="space-y-5"><section className="bg-white border rounded-2xl p-6"><p className="text-sm text-slate-500">{booking.reference}</p><h2 className="text-xl font-bold mt-1">{booking.hotel}</h2><p className="text-slate-600 mt-1">{booking.room}</p><div className="grid sm:grid-cols-2 gap-4 mt-5 text-sm"><div className="flex gap-2 items-start"><CalendarDays size={20} className="text-[#007ACC]"/><div><p className="text-slate-500">Travel dates</p><p className="font-semibold">{booking.check_in} to {booking.check_out}</p></div></div><div className="flex gap-2 items-start"><Users size={20} className="text-[#007ACC]"/><div><p className="text-slate-500">Guests and rooms</p><p className="font-semibold">{booking.guests} guests · {booking.rooms} rooms</p></div></div></div></section>
        <section className="bg-white border rounded-2xl p-6"><h2 className="font-bold text-lg">Account details</h2><p className="mt-3 font-medium">{booking.guest_name||user?.fullName||'Signed-in traveler'}</p><p className="text-sm text-slate-500">{booking.guest_email||user?.primaryEmailAddress?.emailAddress||''}</p></section>
        <section className="bg-white border rounded-2xl p-6"><h2 className="font-bold text-lg flex gap-2 items-center"><CreditCard size={21} className="text-[#007ACC]"/>Payment</h2><p className="mt-3 text-sm text-slate-600">{booking.payment_status==='refund_required'?'A test payment arrived after this booking closed. The booking is not confirmed; review the payment in the Razorpay test dashboard.':booking.status==='confirmed'?(test?'Test payment verified. Your fictional reservation is confirmed.':booking.payment_method==='pay_at_property'?'Pay the total directly at the property. No online payment was collected.':'Your booking is confirmed.'):booking.status==='pending'?(test?'Complete your payment using Razorpay test checkout. No real money will be charged.':'Online payment is not available yet. No payment has been collected.'):'This reservation is no longer active.'}</p>{booking.status==='pending'&&(test?<button disabled={busy} onClick={pay} className="mt-4 w-full rounded-lg bg-[#007ACC] text-white font-semibold py-3 disabled:opacity-50">{busy?'Processing…':'Pay '+amount+' (test)'}</button>:<button disabled className="mt-4 w-full rounded-xl bg-slate-200 text-slate-500 font-semibold py-3">Payment unavailable</button>)}{test&&booking.status!=='confirmed'&&booking.payment_status!=='refund_required'&&<button disabled={busy} onClick={reconcile} className="mt-3 text-sm font-semibold text-[#007ACC]">Check payment status</button>}</section></div>
        <aside className="bg-white border rounded-2xl p-6 self-start space-y-4"><h2 className="font-bold text-lg">Booking summary</h2><div className="flex justify-between text-sm"><span>Status</span><span className="font-semibold capitalize">{booking.status==='pending'?'Awaiting payment':booking.status}</span></div><div className="flex justify-between"><span>{test?'Test payment total':booking.payment_method==='pay_at_property'?'Total due at property':'Room subtotal'}</span><strong>{amount}</strong></div>{!test&&booking.payment_method!=='pay_at_property'&&<p className="text-xs text-slate-500">Final payment total is not available.</p>}{booking.status==='pending'&&<><p className="text-sm text-slate-600">Complete checkout before {new Date(booking.expires_at).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})}.</p><button onClick={cancel} disabled={busy} className="w-full border rounded-xl py-2.5 font-semibold text-red-700">{busy?'Cancelling…':'Cancel reservation'}</button></>}<div className="flex gap-2 text-sm text-slate-500 items-center"><ShieldCheck size={18}/>{test?"Razorpay sandbox · no real charge":"No payment collected here."}</div>{error&&<p role="alert" className="text-red-700 text-sm">{error}</p>}</aside>
      </div>}
    </div>
  </main>
}

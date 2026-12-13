import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Sparkles, ArrowUp, Plus, MapPin, Hotel, Calendar, Users, ArrowLeft, Check } from 'lucide-react'

import { useHotels, recordHotelEngagement } from '../api/hotels'
import { useAuthState } from '../auth/authContext'

const money = n => '₹' + n.toLocaleString('en-IN')
const welcome = { role: 'assistant', text: 'Hi! I’m Sally, your travel companion. Tell me where you want to go, your budget, or what kind of stay you’re looking for. Let’s plan something wonderful.' }
const prompts = ['Find hotels in Goa under ₹4,000', 'Plan a weekend in Jaipur', 'Compare my selected hotels']

export default function SallyWorkspace() {
  const [messages, setMessages] = useState([welcome])
  const [input, setInput] = useState('')
  const [params] = useSearchParams()
  const { getToken, isSignedIn } = useAuthState()
  const detailId = params.get("hotel")
  useEffect(() => { if (isSignedIn && detailId && /^\d+$/.test(detailId)) recordHotelEngagement(getToken, detailId, "view") }, [detailId, getToken, isSignedIn])
  const { hotels: inventory, loading, error } = useHotels()
  const [city, setCity] = useState(params.get('city') || 'All')
  const [budget, setBudget] = useState(20000)
  const [guests, setGuests] = useState(2)
  const [nights, setNights] = useState(2)
  const [tab, setTab] = useState('Hotels')
  const [selected, setSelected] = useState([])
  const [booking, setBooking] = useState(null)
  const [sort, setSort] = useState('Recommended')
  const end = useRef(null)
  useEffect(() => { end.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }) }, [messages])
  const cities = [...new Set(inventory.map(h => h.city))].sort()
  const hotels = inventory.flatMap(h => {
    const room = h.rooms.filter(r => r.capacity >= guests && r.currency === 'INR').sort((a,b)=>Number(a.base_rate)-Number(b.base_rate))[0]
    return room ? [{ ...h, price: Number(room.base_rate), amenities: h.amenities.join(' · '), room: room.name }] : []
  })
  const matches = hotels.filter(h => (city === 'All' || h.city === city) && h.price <= budget).sort((a,b) => sort === 'Price' ? a.price-b.price : Number(b.id === Number(params.get('hotel')))-Number(a.id === Number(params.get('hotel'))))
  const say = text => setMessages(prev => [...prev, { role: 'assistant', text }])
  function send(raw) {
    const text = raw.trim()
    if (!text) return
    setInput('')
    const lower = text.toLowerCase()
    const nextCity = cities.find(c => lower.includes(c.toLowerCase())) || city
    const amount = text.match(/(?:under|budget|below|₹)\s*₹?\s*([\d,]+)/i)
    const nextBudget = amount ? Number(amount[1].replaceAll(',','')) : budget
    setCity(nextCity); setBudget(nextBudget)
    let response
    if (lower.includes('compare')) { setTab('Compare'); response = 'I’ve opened the comparison. Select hotels from the Hotels tab to compare them side by side.' }
    else if (lower.includes('plan') || lower.includes('itinerary')) { setTab('Itinerary'); response = 'I’ve opened a sample weekend itinerary for ' + nextCity + '. You can review it alongside our chat.' }
    else if (nextCity !== city || /hotel|budget|under|below/i.test(text)) { setTab('Hotels'); response = 'I’ve updated your hotel results for ' + nextCity + ' with a maximum of ' + money(nextBudget) + ' per night.' }
    else { response = 'This is a frontend demo. Try a destination, a nightly budget, a hotel comparison, or a weekend itinerary.' }
    setMessages(prev => [...prev, { role: 'user', text }, { role: 'assistant', text: response }])
  }
  function toggleHotel(h) {
    const exists = selected.includes(h.id)
    if (!exists && isSignedIn) recordHotelEngagement(getToken, h.id, "compare")
    setSelected(prev => exists ? prev.filter(id => id !== h.id) : [...prev, h.id])
    say(exists ? h.name + ' removed from comparison.' : h.name + ' added to comparison.')
  }
  function choose(h) { if (isSignedIn) recordHotelEngagement(getToken, h.id, "view"); setBooking(h); setTab('Booking'); say('Your demo booking summary for ' + h.name + ' is ready to review. No payment will be taken.') }
  function reset() { setMessages([welcome]); setInput(''); setCity('All'); setBudget(20000); setGuests(2); setNights(2); setSelected([]); setBooking(null); setTab('Hotels'); setSort('Recommended') }
  const field = 'w-full rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm font-medium text-slate-800'
  return (
    <main className="min-h-screen bg-slate-50 text-slate-900 lg:h-dvh lg:flex lg:flex-col lg:overflow-hidden">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-5 py-4 sm:px-8">
        <Link to="/" className="flex items-center gap-2 font-bold text-xl"><Hotel size={24} className="text-[#007ACC]"/>CheckInn</Link>
        <div className="flex items-center gap-3"><span className="rounded-full bg-sky-50 px-3 py-1 text-xs font-semibold text-[#007ACC]">Demo workspace</span><Link to="/" className="flex items-center gap-2 text-sm text-slate-500"><ArrowLeft size={16}/> Home</Link></div>
      </header>
      <div className="flex flex-col lg:min-h-0 lg:flex-1 lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(340px,400px)]">
        <section className="min-w-0 p-5 sm:p-8 lg:overflow-y-auto">
          <div className="mb-6"><p className="text-xs uppercase tracking-widest font-semibold text-[#007ACC]">Your travel canvas</p><h1 className="mt-2 text-3xl font-bold tracking-tight">Make your next escape.</h1><p className="mt-1 text-slate-500 text-sm">Explore stays, adjust preferences and plan alongside Sally.</p></div>
          <div className="grid gap-3 rounded-2xl border border-slate-200 bg-white p-4 sm:grid-cols-4">
            <label className="text-xs font-semibold text-slate-500"><MapPin size={14} className="inline"/> Destination<select className={field} value={city} onChange={e=>{setCity(e.target.value);say('Destination updated to '+e.target.value+'.');setTab('Hotels')}}><option value="All">All destinations</option>{[...new Set([...cities, ...(city !== "All" ? [city] : [])])].map(c=><option key={c}>{c}</option>)}</select></label>
            <label className="text-xs font-semibold text-slate-500">Nightly budget<input className={field} type="number" min="0" step="500" value={budget} onChange={e=>{setBudget(Math.max(0,Number(e.target.value)));setTab('Hotels')}} onBlur={()=>say('Your nightly budget is '+money(budget)+'.')}/></label>
            <label className="text-xs font-semibold text-slate-500"><Users size={14} className="inline"/> Guests<select className={field} value={guests} onChange={e=>{setGuests(Number(e.target.value));say('Guest count updated to '+e.target.value+'.')}}>{[1,2,3,4].map(n=><option key={n}>{n}</option>)}</select></label>
            <label className="text-xs font-semibold text-slate-500"><Calendar size={14} className="inline"/> Nights<select className={field} value={nights} onChange={e=>{setNights(Number(e.target.value));say('Stay duration updated to '+e.target.value+' nights.')}}>{[1,2,3,4,5,6,7].map(n=><option key={n}>{n}</option>)}</select></label>
          </div>
          <nav className="flex flex-wrap gap-2 my-6" aria-label="Workspace views">{['Hotels','Compare','Itinerary','Booking'].map(t=><button key={t} onClick={()=>setTab(t)} className={'rounded-full px-4 py-2 text-sm font-semibold '+(tab===t?'bg-[#007ACC] text-white':'bg-white border border-slate-200 text-slate-600')}>{t}{t==='Compare'?' ('+selected.length+')':''}</button>)}</nav>
          {tab==='Hotels' && <><div className="flex justify-between items-center mb-4"><h2 className="font-bold text-lg">{matches.length} stays {city === "All" ? "across destinations" : "in " + city}</h2><select aria-label="Sort hotels" value={sort} onChange={e=>setSort(e.target.value)} className="rounded-lg bg-white border px-3 py-2 text-sm"><option>Recommended</option><option>Price</option></select></div><div className="grid gap-4 xl:grid-cols-2">{matches.map(h=><article key={h.id} className="overflow-hidden rounded-2xl bg-white border border-slate-200 shadow-sm"><div className="relative h-48 bg-slate-100 grid place-items-center text-slate-400"><Hotel size={38}/>{h.photos[0] && <img loading="lazy" src={h.photos[0]} alt={h.name} onError={e=>{e.currentTarget.hidden=true}} className="absolute inset-0 w-full h-full object-cover"/>}</div><div className="p-4"><div className="flex justify-between gap-2"><h3 className="font-bold text-lg">{h.name}</h3></div><p className="text-sm text-slate-500 mt-1">{h.city} · {h.room} · {h.amenities}</p><p className="mt-4 font-bold text-xl">{money(h.price)} <span className="font-normal text-xs text-slate-500">/ night from</span></p><div className="flex gap-2 mt-4"><button onClick={()=>toggleHotel(h)} className="flex-1 rounded-lg border px-3 py-2.5 text-sm font-medium">{selected.includes(h.id)?'✓ Selected':'Compare'}</button><button onClick={()=>choose(h)} className="flex-1 rounded-lg bg-[#007ACC] text-white px-3 py-2.5 text-sm font-semibold">View booking</button></div></div></article>)}</div>{loading && <p role="status">Loading hotels…</p>}{error && <p role="alert" className="text-red-700">{error}</p>}{!loading && !error && !matches.length && <p className="p-8 text-center rounded-xl border bg-white">No stays match. Adjust your filters.</p>}</>}
          {tab==='Compare' && <div className="bg-white rounded-2xl border p-5 overflow-x-auto"><h2 className="font-bold text-xl mb-4">Compare your shortlist</h2>{!selected.length?<p className="text-slate-500">Select properties in the Hotels tab to get started.</p>:<table className="text-sm w-full text-left"><thead><tr><th className="p-3">Property</th><th>Nightly rate</th><th>Room</th><th>Amenities</th></tr></thead><tbody>{hotels.filter(h=>selected.includes(h.id)).map(h=><tr className="border-t" key={h.id}><td className="p-3 font-semibold">{h.name}<button onClick={()=>choose(h)} className="block text-xs text-[#007ACC] mt-2">View booking</button></td><td>{money(h.price)}</td><td>{h.room}</td><td>{h.amenities}</td></tr>)}</tbody></table>}</div>}
          {tab==='Itinerary' && <div className="bg-white rounded-2xl border p-5"><h2 className="font-bold text-xl">Sample weekend in {city}</h2>{(city==='Goa'?['Explore the beach and local cafés','Visit Old Goa and enjoy a sunset walk']:city==='Jaipur'?['Explore the old city and Hawa Mahal','Visit Amber Fort and explore local markets']:['Explore local attractions','Discover local cafés and markets']).map((activity,i)=><div key={activity} className="border-t mt-4 pt-4"><p className="text-[#007ACC] font-semibold text-xs">DAY {i+1}</p><p className="mt-2">{activity}</p></div>)}</div>}
          {tab==='Booking' && <div className="rounded-2xl bg-white border p-6"><h2 className="font-bold text-xl">Booking preview</h2>{booking?<><p className="mt-4 font-semibold">{booking.name}</p><p className="text-sm text-slate-500">{guests} guests · {nights} nights</p><p className="border-t mt-5 pt-5 text-2xl font-bold">{money(booking.price*nights)}</p><p className="mt-1 text-xs text-slate-500">Illustrative room subtotal; taxes and availability not verified.</p><button onClick={()=>say('Preview confirmed. This demo does not reserve a room or process payments.')} className="mt-5 bg-[#007ACC] text-white rounded-xl px-5 py-3 font-semibold">Confirm demo preview</button></>:<p className="mt-3 text-slate-500">Choose a hotel to review your booking.</p>}</div>}
        </section>
        <aside className="flex flex-col min-h-[540px] lg:min-h-0 bg-white border-t lg:border-t-0 lg:border-l border-slate-200">
          <div className="p-5 border-b flex items-center gap-3"><div className="rounded-2xl bg-[#007ACC] text-white p-3"><Sparkles size={22}/></div><div className="flex-1"><h2 className="font-bold">Sally</h2><p className="text-xs text-slate-500">Travel copilot · Demo mode</p></div><button aria-label="New conversation" onClick={reset} className="p-2 border rounded-lg"><Plus size={18}/></button></div>
          <div className="flex-1 overflow-y-auto p-5 space-y-4 max-h-[460px] lg:max-h-none" aria-live="polite">{messages.map((m,i)=><div key={i} className={'flex '+(m.role==='user'?'justify-end':'justify-start')}><div className={'max-w-[92%] px-4 py-3 text-sm leading-relaxed rounded-2xl '+(m.role==='user'?'bg-[#007ACC] text-white rounded-br-md':'bg-slate-100 text-slate-800 rounded-bl-md')}>{m.text}</div></div>)}{messages.length===1&&<div className="space-y-2">{prompts.map(p=><button key={p} onClick={()=>send(p)} className="block w-full text-left rounded-xl border px-3 py-3 text-sm hover:bg-sky-50">{p}</button>)}</div>}<div ref={end}/></div>
          <form onSubmit={e=>{e.preventDefault();send(input)}} className="border-t p-4"><div className="flex gap-2 rounded-2xl border border-slate-200 p-2"><input aria-label="Message Sally" value={input} onChange={e=>setInput(e.target.value)} placeholder="Ask Sally anything..." className="min-w-0 flex-1 px-2 outline-none text-sm"/><button disabled={!input.trim()} aria-label="Send message" className="bg-[#007ACC] disabled:opacity-40 text-white rounded-xl p-3"><ArrowUp size={18}/></button></div><p className="text-center text-[11px] text-slate-400 mt-2 flex justify-center items-center gap-1"><Check size={12}/> Live catalog · No live bookings</p></form>
        </aside>
      </div>
    </main>
  )
}

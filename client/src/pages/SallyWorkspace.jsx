import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ArrowUp, Hotel, Plus, Trash2, Sparkles, MapPin, Star, SlidersHorizontal } from 'lucide-react'
import { request } from '../api/backend'
import { useAuthState } from '../auth/authContext'
import { BookingHistory } from '../components/general/BookingPanel'
import { SallyItineraryEditor } from '../components/general/SallyTravelCard'
import SallyMessage from '../components/general/SallyMessage'

const root = '/api/sally'
const field = 'w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800'
const money = v => '₹' + Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 })
const initial = p => ({ city: p.get('city') === 'All' ? '' : p.get('city') || '', check_in: p.get('check_in') || '', check_out: p.get('check_out') || '', guests: Number(p.get('guests') || 2), rooms: Number(p.get('rooms') || 1), nightly_budget: '', required_amenities: [], preferred_amenities: [] })
const prompts = ['Find a hotel for my next trip', 'Compare hotels with good reviews', 'Plan a weekend itinerary with local attractions']

export default function SallyWorkspace() {
  const { isSignedIn, getToken, isLoaded } = useAuthState()
  const [params] = useSearchParams()
  const [criteria, setCriteria] = useState(() => initial(params))
  const [sessions, setSessions] = useState([])
  const [active, setActive] = useState(null)
  const [messages, setMessages] = useState([])
  const [itinerary, setItinerary] = useState(null)
  const [hotels, setHotels] = useState([])
  const [view, setView] = useState(params.get('checkout') === '1' ? 'Trips' : 'Hotels')
  const [selected, setSelected] = useState(() => Number(params.get('hotel')) ? [Number(params.get('hotel'))] : [])
  const [input, setInput] = useState('')
  const handoff = Number(params.get("conversation"))
  const [busy, setBusy] = useState(() => handoff > 0)
  const [error, setError] = useState('')
  const [memory, setMemory] = useState({enabled:false,preferences:''})
  const [memoryOpen, setMemoryOpen] = useState(false)
  const [memoryStatus, setMemoryStatus] = useState('')
  const end = useRef(null)
  const call = (path, method='GET', data) => request(getToken, root+path, {method, ...(data === undefined ? {} : {body:JSON.stringify(data)})})
  useEffect(() => {
    if (!isSignedIn) return
    let cancelled = false
    Promise.all([request(getToken,root+'/conversations'),request(getToken,root+'/memory'),
      handoff>0?request(getToken,root+'/conversations/'+handoff):Promise.resolve(null)]).then(([list,mem,trip])=>{
      if (!cancelled) {
        setSessions(list);setMemory(mem)
        if(trip){
          setActive(trip.id);setMessages(trip.messages);setItinerary(trip.itinerary)
          const w=trip.workspace
          if(w?.criteria){setCriteria({...w.criteria,check_in:w.criteria.check_in||'',check_out:w.criteria.check_out||'',nightly_budget:w.criteria.nightly_budget||''});setHotels(w.hotels||[]);setView(w.view||'Hotels')}
          if(trip.itinerary)setView('Itinerary')
        }
      }
    }).catch(e=>{if(!cancelled)setError(e.message)}).finally(()=>{if(!cancelled&&handoff>0)setBusy(false)})
    return ()=>{cancelled=true}
  }, [isSignedIn,getToken,handoff])
  useEffect(()=>{end.current?.scrollIntoView({block:'nearest',behavior:'smooth'})},[messages,busy])
  function patch(key,value){setCriteria(c=>({...c,[key]:value}))}
  function applyWorkspace(w){
    if(!w?.criteria)return
    setCriteria({...w.criteria,check_in:w.criteria.check_in||'',check_out:w.criteria.check_out||'',nightly_budget:w.criteria.nightly_budget||''})
    setHotels(w.hotels||[]);setView(w.view||'Hotels')
  }
  async function open(id){
    setBusy(true);setError('')
    try{
      const data=await call('/conversations/'+id)
      setActive(id);setMessages(data.messages);setHotels([]);setSelected([]);setCriteria(initial(new URLSearchParams()));setView('Hotels')
      applyWorkspace(data.workspace);setItinerary(data.itinerary);if(data.itinerary)setView('Itinerary')
    }catch(e){setError(e.message)}finally{setBusy(false)}
  }
  function newTrip(){
    setActive(null);setItinerary(null);setMessages([]);setHotels([]);setSelected([]);setCriteria(initial(new URLSearchParams()));setView('Hotels');setError('');setMemoryStatus('')
  }
  async function remove(){
    if(!active||!window.confirm('Delete this conversation?'))return
    setBusy(true)
    try{await call('/conversations/'+active,'DELETE');setSessions(s=>s.filter(x=>x.id!==active));newTrip()}catch(e){setError(e.message)}finally{setBusy(false)}
  }
  async function send(raw){
    const content=raw.trim()
    if(!content||busy)return
    setBusy(true);setInput('');setError('')
    let id=active
    try{
      if(!id){const c=await call('/conversations','POST');id=c.id;setActive(id);setSessions(prev=>[c,...prev])}
      const result=await call('/conversations/'+id+'/messages','POST',{content,criteria:{...criteria,check_in:criteria.check_in||null,check_out:criteria.check_out||null,nightly_budget:criteria.nightly_budget?Number(criteria.nightly_budget):null},selected_ids:selected})
      setMessages(prev=>[...prev,result.user_message,result.message]);if(result.tools_used.some(name=>name==="search_hotels"||name==="compare_hotels"))applyWorkspace(result.workspace)
      setItinerary(result.itinerary);if(result.tools_used.some(n=>['save_itinerary','modify_itinerary','revalidate_itinerary'].includes(n))&&result.itinerary)setView('Itinerary')
      setMemoryStatus(result.memory_status)
      setSessions(await call('/conversations'))
    }catch(e){
      setError(e.message);setInput(content)
      if(id){try{const data=await call('/conversations/'+id);setMessages(data.messages);setItinerary(data.itinerary)}catch{/* Keep visible history if offline. */}}
    }finally{setBusy(false)}
  }
  async function editItinerary(payload){
    if(busy||!active)return
    setBusy(true);setError('')
    try{setItinerary(await call('/conversations/'+active+'/itinerary','PATCH',payload))}
    catch(e){setError(e.message)}finally{setBusy(false)}
  }
  async function saveMemory(){
    setBusy(true);setError('')
    try{const result=await call('/memory','PUT',memory);setMemory(result);setMemoryOpen(false);setMemoryStatus(result.vector_cleanup==='pending'?'cleanup_pending':'')}catch(e){setError(e.message)}finally{setBusy(false)}
  }
  function toggle(id){setSelected(s=>s.includes(id)?s.filter(x=>x!==id):s.length<8?[...s,id]:s)}
  const hotelLink=h=>'/hotels/'+h.id+'?'+new URLSearchParams({city:h.city,guests:criteria.guests,rooms:criteria.rooms,...(criteria.check_in&&criteria.check_out?{check_in:criteria.check_in,check_out:criteria.check_out}:{})})
  if(!isSignedIn)return <main className="min-h-screen bg-slate-50 grid place-items-center p-6"><div className="max-w-md text-center"><Sparkles className="mx-auto mb-4 text-sky-600" size={36}/><h1 className="text-3xl font-bold">Your personal travel assistant</h1><p className="my-4 text-slate-600">{isLoaded?'Sign in to plan trips, compare hotels and keep your conversations.':'Connect your account to continue.'}</p><Link to="/login" className="inline-block rounded-xl bg-[#007ACC] px-6 py-3 text-white font-semibold">Sign in</Link><Link to="/" className="block mt-4 text-sm text-slate-500">Back to CheckInn</Link></div></main>
  return <main className="min-h-screen bg-[#f6f8fa] text-slate-900 lg:h-dvh lg:flex lg:flex-col lg:overflow-hidden">
    <header className="flex items-center justify-between border-b border-slate-200 bg-white px-5 py-4 sm:px-8"><Link to="/" className="flex items-center gap-2 font-bold text-xl"><Hotel size={24} className="text-[#007ACC]"/>CheckInn</Link><Link to="/trips" className="text-sm font-medium text-slate-600">My trips</Link></header>
    <div className="flex flex-col lg:min-h-0 lg:flex-1 lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(360px,490px)]">
      <section className="p-5 sm:p-8 lg:overflow-y-auto min-w-0">
        <div className="mb-6"><h1 className="text-3xl font-bold tracking-tight">Find your perfect stay</h1><p className="mt-1 text-sm text-slate-500">Set your travel details or ask Sally to refine the search.</p></div>
        <form onSubmit={e=>{e.preventDefault();send('Find hotels using my current travel filters.')}} className="bg-white rounded-2xl border border-slate-200 p-4 grid gap-3 grid-cols-2 xl:grid-cols-3">
          <label className="text-xs font-medium text-slate-600">Destination<input className={field} value={criteria.city} onChange={e=>patch('city',e.target.value)} placeholder="City"/></label>
          <label className="text-xs font-medium text-slate-600">Check-in<input className={field} type="date" value={criteria.check_in} onChange={e=>patch('check_in',e.target.value)}/></label>
          <label className="text-xs font-medium text-slate-600">Check-out<input className={field} type="date" value={criteria.check_out} onChange={e=>patch('check_out',e.target.value)}/></label>
          <label className="text-xs font-medium text-slate-600">Guests<input className={field} type="number" min="1" max="50" value={criteria.guests} onChange={e=>patch('guests',Number(e.target.value))}/></label>
          <label className="text-xs font-medium text-slate-600">Rooms<input className={field} type="number" min="1" max="10" value={criteria.rooms} onChange={e=>patch('rooms',Number(e.target.value))}/></label>
          <label className="text-xs font-medium text-slate-600">Nightly budget (all rooms)<input className={field} type="number" min="1" placeholder="Any budget" value={criteria.nightly_budget} onChange={e=>patch('nightly_budget',e.target.value)}/></label>
          <button disabled={busy} className="bg-[#007ACC] text-white rounded-lg px-4 py-2 text-sm font-semibold col-span-2 xl:col-span-3 disabled:opacity-50">Search with Sally</button>
        </form>
        <nav className="flex items-center gap-2 my-6 border-b border-slate-200">{['Hotels','Compare','Itinerary','Trips'].map(t=><button key={t} onClick={()=>setView(t)} className={'px-4 py-3 text-sm font-semibold border-b-2 '+(view===t?'border-sky-600 text-sky-700':'border-transparent text-slate-500')}>{t}{t==='Compare'&&selected.length?' ('+selected.length+')':''}</button>)}</nav>
        {view==='Itinerary'?<SallyItineraryEditor plan={itinerary} onEdit={editItinerary} onRecheck={()=>send('Revalidate my saved itinerary using current sources, routes and weather.')} busy={busy}/>:view==='Trips'?<BookingHistory/>:<>
          {view==='Compare'&&<button disabled={busy||selected.length<2} onClick={()=>send('Compare my selected hotels using prices, amenities, cancellation policies and review evidence.')} className="mb-4 rounded-lg bg-[#007ACC] text-white px-4 py-2 text-sm font-semibold disabled:opacity-50">Compare selected hotels</button>}
          {!hotels.length?<div className="bg-white rounded-2xl border border-dashed border-slate-300 py-16 px-4 text-center"><Hotel className="mx-auto mb-3 text-slate-400" size={32}/><h2 className="font-semibold">Your hotel results appear here</h2><p className="mt-2 text-sm text-slate-500">Tell Sally your destination and budget to get started.</p></div>:<div className="grid gap-4 xl:grid-cols-2">
            {(view==='Compare'&&selected.length?hotels.filter(h=>selected.includes(h.id)):hotels).map(h=><article key={h.id} className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
              {h.photos?.[0]&&<img src={h.photos[0]} alt={h.name} className="w-full h-44 object-cover" loading="lazy"/>}
              <div className="p-4"><div className="flex justify-between gap-2"><h2 className="font-bold text-lg">{h.name}</h2>{h.rating!==null&&<span className="text-sm font-semibold flex items-center gap-1"><Star size={14} className="text-amber-500"/>{h.rating}</span>}</div>
              <p className="text-sm text-slate-500 flex gap-1 items-center"><MapPin size={14}/>{h.city} · {h.review_count} verified reviews {h.is_demo?' · Test property':''}</p>
              <p className="text-sm mt-2">{h.amenities.join(' · ')||'Amenities not listed'}</p>
              {h.missing_required?.length>0&&<p className="text-xs text-amber-700 mt-2">Missing: {h.missing_required.join(', ')}</p>}
              {h.reviews?.length>0&&<p className="text-xs text-slate-600 mt-2 line-clamp-3">Recent review: {h.reviews[0].comment||h.reviews[0].rating+'/5'}</p>}
              {view==='Compare'&&<p className="mt-2 text-xs text-slate-600">{h.cancellation_policy}</p>}
              <div className="mt-4 border-t pt-3 flex flex-wrap items-end justify-between gap-3"><div>{h.nightly_price!==null?<><div className="text-xl font-bold">{money(h.nightly_price)}<span className="text-xs font-normal text-slate-500"> / night</span></div><p className="text-xs text-slate-500">{h.stay_total?money(h.stay_total)+' room subtotal':'Indicative rate · select dates'}</p></>:<p className="text-sm text-slate-500">No matching room</p>}<p className="text-xs text-slate-500">{h.room}</p></div><div className="flex gap-2"><button disabled={busy} onClick={()=>toggle(h.id)} className={'border rounded-lg px-3 py-2 text-xs font-semibold '+(selected.includes(h.id)?'bg-sky-50 text-sky-700 border-sky-300':'border-slate-200')}>{selected.includes(h.id)?'Selected':'Compare'}</button><Link to={hotelLink(h)} className="bg-[#007ACC] rounded-lg px-3 py-2 text-xs text-white font-semibold">View stay</Link></div></div></div>
            </article>)}
          </div>}
        </>}
      </section>
      <aside className="border-l border-slate-200 bg-white flex flex-col min-h-[650px] lg:min-h-0">
        <div className="p-4 border-b border-slate-200"><div className="flex items-center justify-between"><div className="flex gap-3 items-center"><div className="rounded-full bg-sky-100 p-2.5 text-sky-700"><Sparkles size={20}/></div><div><h2 className="font-bold">Sally</h2><p className="text-xs text-slate-500">Your travel assistant</p></div></div><div className="flex items-center gap-2"><button title="Memory settings" aria-label="Memory settings" onClick={()=>setMemoryOpen(v=>!v)} className="p-2 text-slate-600"><SlidersHorizontal size={18}/></button><button disabled={busy} title="New trip" onClick={newTrip} className="p-2 text-slate-600"><Plus size={20}/></button></div></div>
          <div className="flex gap-2 mt-4"><select aria-label="Conversation history" className={field} disabled={busy} value={active||''} onChange={e=>e.target.value?open(Number(e.target.value)):newTrip()}><option value="">New conversation</option>{sessions.map(s=><option key={s.id} value={s.id}>{s.title}</option>)}</select><button disabled={busy||!active} aria-label="Delete conversation" onClick={remove} className="p-2 text-slate-500 disabled:opacity-30"><Trash2 size={17}/></button></div>
          {memoryOpen&&<div className="mt-3 bg-slate-50 rounded-xl p-3 text-sm"><label className="flex gap-2 font-medium"><input type="checkbox" checked={memory.enabled} onChange={e=>setMemory(m=>({...m,enabled:e.target.checked}))}/> Personalize across conversations</label><p className="text-xs text-slate-500 my-2">When on, Sally can use relevant past messages for future trips. Chats remain saved when off.</p><textarea disabled={!memory.enabled} className={field} placeholder="Your travel preferences (optional)" value={memory.preferences} maxLength={2000} onChange={e=>setMemory(m=>({...m,preferences:e.target.value}))}/><button disabled={busy} onClick={saveMemory} className="mt-2 text-sky-700 font-semibold">Save settings</button></div>}
        </div>
        <div className="min-w-0 flex-1 overflow-y-auto overflow-x-hidden p-4 space-y-4">
          {!messages.length&&<div className="pt-5"><h3 className="text-xl font-bold">Where are we going?</h3><p className="text-sm text-slate-500 my-3">Tell me what matters to you. I can compare stays, research local attractions and build a dated itinerary.</p>{prompts.map(p=><button disabled={busy} key={p} onClick={()=>send(p)} className="block text-left w-full border border-slate-200 rounded-lg px-3 py-2.5 text-sm mb-2 hover:border-sky-300">{p}</button>)}</div>}
          {messages.map(m=><SallyMessage key={m.id} role={m.role} content={m.content} attachment={m.attachment}/>)}
          {busy&&<p className="text-sm text-slate-500 animate-pulse">Sally is working on your request…</p>}
          {error&&<p role="alert" className="text-sm text-red-700 bg-red-50 p-3 rounded-lg">{error}</p>}
          {memoryStatus==='unavailable'&&<p className="text-xs text-slate-500">Past-trip memory is temporarily unavailable; this chat is still saved.</p>}
          {memoryStatus==='cleanup_pending'&&<p className="text-xs text-slate-500">Memory is disabled. Vector cleanup could not be completed.</p>}
          <div ref={end}/>
        </div>
        <form className="border-t p-4" onSubmit={e=>{e.preventDefault();send(input)}}><div className="flex items-end gap-2 border border-slate-200 rounded-xl p-2"><textarea value={input} maxLength={4000} onChange={e=>setInput(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();if(!busy&&input.trim())send(input)}}} rows={2} placeholder="Ask Sally anything about your stay…" className="flex-1 resize-none outline-none text-sm p-2"/><button type="submit" disabled={busy||!input.trim()} aria-label="Send message" className="rounded-lg bg-[#007ACC] p-2.5 text-white disabled:opacity-40"><ArrowUp size={20}/></button></div><p className="text-xs text-slate-400 mt-2 text-center">Enter to send · Shift+Enter for a new line</p></form>
      </aside>
    </div>
  </main>
}

import { CalendarDays, CloudSun, MapPin, ExternalLink, Clock, Trash2 } from 'lucide-react'

const safeLink = value => { try { const u=new URL(value); return ['https:','http:'].includes(u.protocol)&&!u.username&&!u.password?u.href:null } catch {return null} }
const timestamp = value => value && !Number.isNaN(Date.parse(value)) ? new Date(value).toLocaleString() : 'Unknown'
const shell='rounded-xl border border-slate-200 bg-white p-4 space-y-3 text-sm text-slate-700'
const muted='text-xs text-slate-500'
export function Source({source}) {
  if(!source)return <p className={muted}>Not verified</p>
  const href=safeLink(source.url)
  return <div className="rounded-lg bg-slate-50 p-3 space-y-1 break-words">
    {source.excerpt&&<p>“{source.excerpt}”</p>}
    {href&&<a href={href} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-xs font-medium text-sky-700 underline underline-offset-2">{source.title||new URL(href).hostname}<ExternalLink size={12}/></a>}
    <p className={muted}>Retrieved {timestamp(source.checked_at)} · {source.source_type||'Web source'}{source.evidence_type?' · '+source.evidence_type:''}</p>
  </div>
}
function Provider({data}){const url=safeLink(data.source_url);return <p className={muted}>{url?<a className="underline" href={url} target="_blank" rel="noopener noreferrer">{data.provider}</a>:data.provider} · {timestamp(data.checked_at)}</p>}
function Weather({data}) {
  if(!data)return null
  if(data.error)return <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">{data.error}</p>
  const c=data.current||{}
  return <div className={shell}><h3 className="font-semibold flex items-center gap-2"><CloudSun size={19}/> Weather · {data.place?.name}</h3>
    {c.temperature_2m!=null&&<div className="flex items-end gap-3"><span className="text-3xl font-semibold text-slate-900">{c.temperature_2m}°C</span><span className={muted}>Current model conditions · {c.time?.replace('T',' ')}</span></div>}
    <div className="space-y-1">{(data.daily||[]).map(d=><div key={d.time} className="flex justify-between gap-2 border-t border-slate-100 py-2 text-xs"><span>{d.time}</span><span>{d.temperature_2m_min??'—'} – {d.temperature_2m_max??'—'}°C</span><span>Rain {d.precipitation_probability_max==null?'—':d.precipitation_probability_max+'%'}</span></div>)}</div>
    <p className={muted}>{data.forecast_note}</p><Provider data={data}/></div>
}
function Route({data}) {
  if(!data)return null
  if(data.error)return <p className="text-xs text-amber-700">{data.error}</p>
  return <div className="rounded-lg bg-slate-50 p-3 space-y-1"><p className="font-medium flex gap-1.5 items-center"><MapPin size={15}/>{data.origin} → {data.destination}</p><p>{data.distance_km} km · {data.duration_minutes} min · {data.mode}</p>{data.fits===false&&<p className="text-amber-700">Only {data.gap_minutes} min between appointments. Adjust the schedule.</p>}<p className={muted}>{data.note}</p><Provider data={data}/></div>
}
export function SallyItineraryEditor({plan,onEdit,onRecheck,busy=false}) {
  if(!plan)return <div className={shell}><CalendarDays size={24}/><h3 className="font-semibold">Plan your trip with Sally</h3><p>Ask for a dated itinerary in the chat. Your saved activities will appear here.</p></div>
  return <div className="space-y-4"><div className={shell}><div className="flex flex-wrap justify-between gap-2"><div><h3 className="text-lg font-semibold text-slate-900">{plan.city} itinerary</h3><p className={muted}>{plan.start_date} – {plan.end_date} · {plan.guests} guests · {plan.mode}</p></div>{onRecheck&&<button disabled={busy} className="rounded-lg bg-sky-700 px-3 py-2 text-white text-xs font-semibold disabled:opacity-50" onClick={onRecheck}>Recheck trip</button>}</div>
  <p className="text-amber-800 text-xs">Proposed schedule · {plan.schedule_status==='needs_review'?'route gaps need review':'venue access and opening hours still need confirmation'}</p>
  {plan.budget_inr&&<p>Target budget: ₹{plan.budget_inr.toLocaleString('en-IN')} · Actual total not verified</p>}
  <p className={muted}>Route/weather checked: {timestamp(plan.checked_at)}</p></div>
  {plan.activities.map((a,i)=><article key={plan.version+'-'+i} className={shell}>
    <div className="flex items-center gap-2 text-xs text-slate-500"><CalendarDays size={14}/>{a.visit_date}<Clock size={14}/>{a.start.slice(0,5)} · {a.minutes} min</div><h4 className="font-semibold text-slate-900">{a.place}</h4>
    <Route data={a.travel_from_previous}/>
    <details><summary className="cursor-pointer font-medium text-sky-700">Visitor reviews, ticket and hours evidence</summary><div className="mt-2 space-y-2"><p className={muted}>Visitor-review evidence</p><Source source={a.review}/><p className={muted}>Published hours</p><Source source={a.hours}/><p className={muted}>Admission</p><Source source={a.ticket}/>{a.source_recheck_required&&<><p className="text-xs text-amber-700">Earlier excerpts need re-reading. Newly retrieved sources:</p>{(a.fresh_sources||[]).map((s,j)=><Source key={j} source={s}/>)}</>}</div></details>
    {onEdit&&<form onSubmit={e=>{e.preventDefault();const f=new FormData(e.currentTarget);onEdit({version:plan.version,activity_index:i,action:'reschedule',start:f.get('start'),minutes:Number(f.get('minutes'))})}} className="flex flex-wrap items-end gap-2 border-t pt-3"><label className={muted}>Start<input name="start" type="time" required defaultValue={a.start.slice(0,5)} className="block rounded-md border border-slate-200 p-2 text-slate-800"/></label><label className={muted}>Minutes<input name="minutes" type="number" min="15" max="480" required defaultValue={a.minutes} className="block w-20 rounded-md border border-slate-200 p-2 text-slate-800"/></label><button disabled={busy} className="rounded-md border px-3 py-2 text-xs font-medium">Save</button><button type="button" disabled={busy||plan.activities.length<=1} onClick={()=>onEdit({version:plan.version,activity_index:i,action:'remove'})} aria-label={'Remove '+a.place} className="p-2 text-slate-500 disabled:opacity-30"><Trash2 size={16}/></button></form>}
  </article>)}
  <Weather data={plan.weather}/><ul className="list-disc pl-5 space-y-1 text-xs text-slate-500">{(plan.notes||[]).map((n,i)=><li key={i}>{n}</li>)}</ul></div>
}
export default function SallyTravelCard({attachment:a}) {
  if(!a)return null
  if(a.kind==='travel_bundle')return <div className="space-y-3">{a.cards.map((c,i)=><SallyTravelCard key={i} attachment={c}/>)}</div>
  if(a.kind==='travel_weather')return <Weather data={a.weather}/>
  if(a.kind==='travel_route')return <Route data={a.route}/>
  if(a.kind==='travel_itinerary')return <SallyItineraryEditor plan={a.plan}/>
  if(a.kind==='travel_facts'||a.kind==='travel_sources')return <div className={shell}><h3 className="font-semibold">{a.kind==='travel_facts'?'Published information':'Research sources'}</h3>{(a.facts||a.sources||[]).map((s,i)=><Source key={i} source={s}/>)}</div>
  if(a.kind==='travel_places')return <div className={shell}><h3 className="font-semibold">Places to explore</h3>{a.places.map((p,i)=><div key={i} className="border-t pt-3 space-y-2"><h4 className="font-semibold flex gap-2 items-center"><MapPin size={16}/>{p.place}</h4><p className={muted}>Visitor-review evidence · {p.city}</p><Source source={p.review}/>{p.detail&&<Source source={p.detail}/>}</div>)}</div>
  return null
}

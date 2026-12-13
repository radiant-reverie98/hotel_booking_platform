import { Hotel, MapPin } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useTrendingHotels } from '../../api/hotels'

export default function FeaturedStays() {
  const { hotels, mode, loading, error } = useTrendingHotels()
  return (
    <section id="hotels" className="py-24 bg-white font-sans">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="text-center max-w-2xl mx-auto mb-14">
          <h2 className="text-3xl md:text-4xl font-bold text-[#0F172A] tracking-tight mb-4">{mode === 'trending' ? 'Trending hotels' : 'Explore hotels'}</h2>
          <p className="text-lg text-slate-600">{mode === 'trending' ? 'Popular with CheckInn travelers over the past 7 days.' : 'Discover approved stays across our destinations.'}</p>
        </div>
        {loading && <p role="status" className="text-center text-slate-500">Loading hotels…</p>}
        {error && <p role="alert" className="text-center text-red-700">{error}</p>}
        {!loading && !error && !hotels.length && <p className="text-center text-slate-500">No real published hotels yet.</p>}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-8">
          {hotels.slice(0, 6).map(hotel => {
            const room = [...hotel.rooms].sort((a,b) => Number(a.base_rate)-Number(b.base_rate))[0]
            return <article key={hotel.id} className="group rounded-2xl border border-slate-200 shadow-sm overflow-hidden hover:shadow-lg transition-shadow">
              <div className="relative h-56 overflow-hidden bg-slate-100 grid place-items-center text-slate-400">
                <Hotel size={40}/>
                {hotel.photos[0] && <img loading="lazy" src={hotel.photos[0]} alt={hotel.name} onError={e=>{e.currentTarget.hidden=true}} className="absolute inset-0 w-full h-full object-cover group-hover:scale-105 transition-transform"/>}
              </div>
              <div className="p-6">
                <h3 className="font-bold text-lg text-slate-900">{hotel.name}</h3>
                <p className="text-sm text-slate-500 mt-1 flex items-center gap-1"><MapPin size={14}/>{hotel.city} · {hotel.property_type}</p>
                <div className="flex flex-wrap gap-2 my-5">{hotel.amenities.slice(0,4).map(a=><span key={a} className="text-xs bg-slate-50 border rounded-md px-2 py-1">{a}</span>)}</div>
                <div className="flex justify-between items-center gap-2 border-t pt-4">
                  <div>{room ? <><span className="font-bold text-lg">{new Intl.NumberFormat('en-IN',{style:'currency',currency:room.currency,maximumFractionDigits:0}).format(Number(room.base_rate))}</span><span className="text-xs text-slate-500"> / night from</span></> : 'Rates unavailable'}</div>
                  <Link to={'/workspace?city='+encodeURIComponent(hotel.city)+'&hotel='+hotel.id} className="text-sm font-semibold text-[#007ACC] border border-[#007ACC] px-3 py-2 rounded-lg">View details</Link>
                </div>
              </div>
            </article>
          })}
        </div>
        <div className="flex justify-center mt-14"><Link to="/workspace?city=All" className="bg-[#007ACC] text-white font-semibold px-8 py-3.5 rounded-xl">View all hotels</Link></div>
      </div>
    </section>
  )
}

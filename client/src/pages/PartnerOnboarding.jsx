import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Building2, CheckCircle2, ClipboardList, ShieldCheck } from 'lucide-react'
import { useAuthState } from '../auth/authContext'
import { partnerRequest } from '../api/partners'

const blank = { contact_name: '', contact_email: '', contact_phone: '', business_name: '', property_name: '', property_type: '', address: '', city: '', state: '', country: '', room_count: null, description: '', confirmed: false }
const groups = [
  { title: 'Contact details', description: 'Tell us who will manage this property.', fields: [['contact_name', 'Full name'], ['contact_email', 'Business email', 'email'], ['contact_phone', 'Phone number', 'tel']] },
  { title: 'Property details', description: 'Introduce your accommodation to CheckInn.', fields: [['business_name', 'Legal business name'], ['property_name', 'Property name'], ['property_type', 'Property type', 'select'], ['room_count', 'Number of rooms', 'number'], ['address', 'Street address', 'textarea'], ['city', 'City'], ['state', 'State / region'], ['country', 'Country'], ['description', 'Property description (optional)', 'textarea']] }
]
const types = ['hotel', 'resort', 'guesthouse', 'hostel', 'homestay', 'apartment']
const inputClass = 'w-full rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm outline-none focus:border-[#007ACC] focus:ring-2 focus:ring-[#007ACC]/20 disabled:bg-slate-50'

function ApplicationForm() {
  const { getToken } = useAuthState()
  const [form, setForm] = useState(blank)
  const [record, setRecord] = useState(null)
  const [loading, setLoading] = useState(true)
  const [loadFailed, setLoadFailed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    let live = true
    partnerRequest(getToken).then(data => {
      if (!live) return
      if (data) {
        setRecord(data)
        setForm(Object.fromEntries(Object.keys(blank).map(key => [key, data[key]])))
      }
      setLoadFailed(false)
    }).catch(err => { if (live) { setError(err.message); setLoadFailed(true) } })
      .finally(() => { if (live) setLoading(false) })
    return () => { live = false }
  }, [getToken, retry])

  const submitted = record?.status === 'submitted'
  function change(key, value) { setForm(previous => ({ ...previous, [key]: value })); setNotice('') }
  async function save(submit) {
    setBusy(true); setError(''); setNotice('')
    try {
      const draft = await partnerRequest(getToken, '', { method: 'PUT', body: JSON.stringify(form) })
      setRecord(draft)
      if (submit) {
        const result = await partnerRequest(getToken, '/submit', { method: 'POST' })
        setRecord(result); setNotice('Application submitted. Your property is awaiting review.')
      } else setNotice('Draft saved. You can return and continue later.')
    } catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }
  if (loading) return <div className="rounded-2xl border bg-white p-8">Loading your application…</div>
  if (loadFailed) return <div className="rounded-2xl border bg-white p-8"><p role="alert">{error}</p><button className="mt-4 rounded-lg bg-[#007ACC] px-5 py-2 text-white" onClick={() => { setLoading(true); setError(''); setRetry(v => v + 1) }}>Retry</button></div>
  return <form onSubmit={event => { event.preventDefault(); save(true) }} className="space-y-5">
    {submitted && <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-5 text-emerald-800"><CheckCircle2 className="mb-2" /><h2 className="font-bold">Application submitted</h2><p className="text-sm">Your application is awaiting review. Hotel-owner access has not been granted yet.</p></div>}
    {error && <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-red-700">{error}</p>}
    {notice && <p role="status" className="rounded-xl bg-emerald-50 p-4 text-emerald-800">{notice}</p>}
    {groups.map(group => <section key={group.title} className="rounded-2xl border border-slate-200 bg-white p-6 sm:p-8 shadow-sm">
      <h2 className="text-xl font-bold text-slate-900">{group.title}</h2><p className="mt-1 mb-6 text-sm text-slate-500">{group.description}</p>
      <div className="grid gap-5 sm:grid-cols-2">
        {group.fields.map(([key, label, type]) => <label key={key} className={type === 'textarea' ? 'sm:col-span-2' : ''}><span className="mb-2 block text-sm font-semibold text-slate-700">{label}</span>
          {type === 'select' ? <select className={inputClass} value={form[key]} disabled={busy || submitted} required onChange={e => change(key, e.target.value)}><option value="">Select property type</option>{types.map(t => <option key={t} value={t}>{t[0].toUpperCase() + t.slice(1)}</option>)}</select> : type === 'textarea' ? <textarea className={inputClass} rows={3} maxLength={2000} required={key !== 'description'} value={form[key]} disabled={busy || submitted} onChange={e => change(key, e.target.value)} /> : <input className={inputClass} type={type || 'text'} required maxLength={200} min={type === 'number' ? 1 : undefined} max={type === 'number' ? 100000 : undefined} value={form[key] ?? ''} disabled={busy || submitted} onChange={e => change(key, type === 'number' ? (e.target.value === '' ? null : Number(e.target.value)) : e.target.value)} />}
        </label>)}
      </div>
    </section>)}
    <section className="rounded-2xl border border-slate-200 bg-white p-6">
      <label className="flex items-start gap-3 text-sm text-slate-700"><input className="mt-1 accent-[#007ACC]" type="checkbox" required checked={form.confirmed} disabled={busy || submitted} onChange={e => change('confirmed', e.target.checked)} />I confirm these property details are accurate and I am authorized to apply on behalf of this business.</label>
      {!submitted && <div className="mt-6 flex flex-wrap justify-end gap-3"><button type="button" disabled={busy} onClick={() => save(false)} className="rounded-xl border border-slate-200 px-5 py-3 font-semibold text-slate-700 disabled:opacity-50">Save draft</button><button type="submit" disabled={busy} className="rounded-xl bg-[#007ACC] px-6 py-3 font-semibold text-white disabled:opacity-50">{busy ? 'Saving…' : 'Submit application'}</button></div>}
    </section>
  </form>
}

export default function PartnerOnboarding() {
  const { configured, isLoaded, isSignedIn, user } = useAuthState()
  return <main className="min-h-screen bg-[#F8FAFC]">
    <header className="border-b bg-white"><div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-5"><Link to="/" className="flex items-center gap-2 text-xl font-bold text-[#0F172A]"><Building2 className="text-[#007ACC]" /> CheckInn</Link><Link to="/" className="text-sm font-medium text-slate-600 hover:text-[#007ACC]">Back to home</Link></div></header>
    <div className="mx-auto max-w-7xl px-6 py-12">
      <div className="mb-9"><span className="rounded-full bg-[#007ACC]/10 px-3 py-1 text-sm font-semibold text-[#007ACC]">Partner program</span><h1 className="mt-4 text-4xl font-bold tracking-tight text-[#0F172A]">List your property on CheckInn</h1><p className="mt-3 max-w-2xl text-slate-600">Tell us about your business and accommodation. Save your details and submit your application for review.</p></div>
      <div className="grid items-start gap-8 lg:grid-cols-[1fr_300px]">
        {configured && !isLoaded ? <p>Loading your session…</p> : isSignedIn ? <ApplicationForm key={user?.id} /> : <section className="rounded-2xl border bg-white p-8"><h2 className="text-2xl font-bold">Become a CheckInn partner</h2><p className="my-4 text-slate-600">{configured ? 'Sign in or create an account to start your application.' : 'Authentication is not configured. Add your Clerk publishable key first.'}</p><Link to="/login" className="inline-block rounded-xl bg-[#007ACC] px-6 py-3 font-semibold text-white">Sign in</Link><Link to="/register" className="ml-4 text-[#007ACC] font-semibold">Create account</Link></section>}
        <aside className="space-y-4"><div className="rounded-2xl border border-slate-200 bg-white p-6"><ClipboardList className="mb-3 text-[#007ACC]" /><h2 className="font-bold">How it works</h2><ol className="mt-4 space-y-3 text-sm text-slate-600"><li>1. Add contact and property details.</li><li>2. Save your draft or submit it.</li><li>3. Wait for application review.</li></ol></div><div className="rounded-2xl bg-[#EAF4FC] p-6"><ShieldCheck className="mb-3 text-[#007ACC]" /><h2 className="font-bold">Your application is private</h2><p className="mt-2 text-sm text-slate-600">Only your signed-in account can access or edit your application.</p></div></aside>
      </div>
    </div>
  </main>
}

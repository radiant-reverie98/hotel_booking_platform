import { Fragment } from 'react'
import SallyTravelCard from './SallyTravelCard'
import SallyBookingCard from './SallyBookingCard'

// Render the Markdown subset Sally uses as React text nodes, never injected HTML.
const inline = (value) => String(value).split(/(\*\*[^*\n]+\*\*|__[^_\n]+__|`[^`\n]+`|\*[^*\n]+\*|\[[^\]\n]+\]\([^\s)]+\))/g).map((part,i)=>{
  if (/^(\*\*|__)/.test(part)) return <strong key={i} className="font-semibold text-slate-900">{part.slice(2,-2)}</strong>
  if (part.startsWith('`')&&part.endsWith('`')) return <code key={i} className="rounded bg-slate-100 px-1 py-0.5 break-all text-xs">{part.slice(1,-1)}</code>
  if (part.startsWith('*')&&part.endsWith('*')) return <em key={i}>{part.slice(1,-1)}</em>
  const link=part.match(/^\[([^\]]+)\]\(([^)]+)\)$/)
  if(link) return <span key={i}>{link[1]}</span>
  return <Fragment key={i}>{part}</Fragment>
})
const cells = (line) => line.trim().replace(/^\|/,'').replace(/\|$/,'').split('|').map(c=>c.trim())
const tableSeparator = line => !!line && line.includes('|') && cells(line).every(c=>/^:?-{3,}:?$/.test(c))
const listItem = line => line.match(/^\s*(?:(\d+)[.)]|[-*+])\s+(.+)$/)
const heading = line => line.match(/^#{1,6}\s+(.+)$/)
const divider = line => /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/.test(line)

export default function SallyMessage({ content, role, attachment }) {
  if(role==='user') return <div className="ml-auto max-w-[86%] rounded-2xl rounded-br-md bg-[#007ACC] px-4 py-3 text-sm leading-relaxed text-white whitespace-pre-wrap break-words">{content}</div>
  const lines=String(content||'').replace(/\r\n/g,'\n').split('\n')
  const blocks=[]
  for(let i=0;i<lines.length;){
    const line=lines[i]
    if(!line.trim()){i++;continue}
    const start=i
    if(line.includes('|')&&tableSeparator(lines[i+1])){
      const headers=cells(line), rows=[]
      i+=2
      while(i<lines.length&&lines[i].includes('|')&&lines[i].trim()) rows.push(cells(lines[i++]))
      blocks.push(<div key={start} tabIndex={0} role="region" aria-label="Hotel comparison table" className="w-full min-w-0 overflow-x-auto rounded-xl border border-slate-200 focus:outline-2 focus:outline-sky-500"><table className="w-full border-collapse text-left text-xs leading-relaxed"><thead className="bg-slate-100 text-slate-700"><tr>{headers.map((h,j)=><th scope="col" key={j} className="px-3 py-2.5 font-semibold align-top whitespace-nowrap">{inline(h)}</th>)}</tr></thead><tbody>{rows.map((row,j)=><tr key={j} className="border-t border-slate-200 even:bg-slate-50">{headers.map((_,k)=><td key={k} className="px-3 py-2.5 align-top min-w-[80px]">{inline(row[k]||'')}</td>)}</tr>)}</tbody></table></div>)
      continue
    }
    if(line.trim().startsWith('```')){
      const code=[];i++
      while(i<lines.length&&!lines[i].trim().startsWith('```'))code.push(lines[i++])
      if(i<lines.length)i++
      blocks.push(<pre key={start} className="overflow-x-auto rounded-lg bg-slate-100 p-3 text-xs">{code.join('\n')}</pre>);continue
    }
    if(divider(line)){blocks.push(<hr key={start} className="border-slate-200"/>);i++;continue}
    const h=heading(line)
    if(h){blocks.push(<h3 key={start} className="text-base font-semibold text-slate-900">{inline(h[1])}</h3>);i++;continue}
    const li=listItem(line)
    if(li){
      const ordered=Boolean(li[1]), items=[]
      while(i<lines.length){
        const match=listItem(lines[i]);if(!match||Boolean(match[1])!==ordered)break
        items.push(<li key={i} className="pl-1">{inline(match[2])}</li>);i++
      }
      const List=ordered?'ol':'ul'
      blocks.push(<List key={start} start={ordered?Number(li[1]):undefined} className={'pl-5 space-y-1.5 '+(ordered?'list-decimal':'list-disc')}>{items}</List>);continue
    }
    const paragraph=[line];i++
    while(i<lines.length&&lines[i].trim()&&!listItem(lines[i])&&!heading(lines[i])&&!divider(lines[i])&&!lines[i].trim().startsWith('```')&&!(lines[i].includes('|')&&tableSeparator(lines[i+1])))paragraph.push(lines[i++])
    blocks.push(<p key={start} className="whitespace-pre-wrap break-words">{inline(paragraph.join('\n'))}</p>)
  }
  return <div className="min-w-0 w-full space-y-2"><div className="w-full min-w-0 rounded-2xl rounded-tl-md border border-slate-200 bg-white px-3.5 py-3.5 text-sm leading-relaxed text-slate-700 space-y-3">{blocks}</div><Artifact attachment={attachment}/></div>
}

function Artifact({attachment}) {
  if(!attachment)return null
  if(attachment.kind==='combined')return <div className="space-y-3">{attachment.cards.map((c,i)=><Artifact key={i} attachment={c}/>)}</div>
  return <><SallyBookingCard attachment={attachment}/><SallyTravelCard attachment={attachment}/></>
}

import {useState, type ReactNode} from 'react'
import {ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight, FolderOpen, Search, X} from 'lucide-react'

export type Column<T> = {
  title: string
  cell: (item: T) => ReactNode
  sort?: (item: T) => number | string
  right?: boolean
  width?: string
}

export function Records<T extends { id: string }>({cols, rows, onOpen, empty, pageSize = 16, rowLabel}: {
  cols: Column<T>[]
  rows: T[]
  onOpen: (item: T) => void
  empty: ReactNode
  pageSize?: number
  rowLabel: (item: T) => string
}) {
  const [page, setPage] = useState(0)
  const [sort, setSort] = useState({col:-1, ascending:true})
  const compare = cols[sort.col]?.sort
  const sorted = !compare ? rows : rows.slice().sort((a,b) => {
    const x = compare(a), y = compare(b)
    const diff = typeof x === 'number' && typeof y === 'number'
      ? x-y : String(x).localeCompare(String(y), 'zh-CN', { numeric: true })
    return diff * (sort.ascending ? 1 : -1)
  })
  const pages = Math.ceil(rows.length / pageSize)
  const current = Math.min(page, Math.max(0, pages-1))
  const start = current * pageSize
  if (!rows.length) return <div className="biz-empty"><FolderOpen size={28} aria-hidden/>{empty}</div>
  return <>
    <div className="biz-table-scroll">
      <table className="biz-table">
        <thead>
        <tr>{cols.map((col,i) => {
          const active = i === sort.col
          const Arrow = !active ? ArrowUpDown : sort.ascending ? ArrowUp : ArrowDown
          return <th key={col.title || i} scope="col" style={{ width:col.width }} className={col.right ? 'biz-t-right' : ''}
            aria-sort={active ? sort.ascending ? 'ascending' : 'descending' : undefined}>
            {col.sort ?
              <button type="button" className={'biz-sort' + (active ? ' selected' : '')}
                onClick={()=> {setPage(0); setSort({col:i, ascending:active ? !sort.ascending : true})}}>
                {col.title}<Arrow size={12}/>
              </button>
            : col.title}
          </th>
        })}</tr>
        </thead>
        <tbody>
        {sorted.slice(start, start+pageSize).map(item => <tr key={item.id} onClick={e=>{
          if (!(e.target as HTMLElement).closest('button,a,input,select,textarea')) onOpen(item)
        }}>
          {cols.map((col,i) => <td key={col.title || i} className={col.right ? 'biz-t-right' : ''} data-label={col.title}>
            {i===0 ? <button type="button" className="biz-row-open" aria-label={'查看'+rowLabel(item)} onClick={()=>onOpen(item)}>
              {col.cell(item)}
            </button> : col.cell(item)}
          </td>)}
        </tr>)}
        </tbody>
      </table>
    </div>
    {pages>1 && <div className="biz-pagination">
      <span>共 {rows.length} 条</span>
      <div className="biz-inline">
        <button type="button" aria-label="上一页" disabled={current===0} onClick={()=>setPage(current-1)}><ChevronLeft size={15}/></button>
        <span>{current+1} / {pages}</span>
        <button type="button" aria-label="下一页" disabled={current>=pages-1} onClick={()=>setPage(current+1)}><ChevronRight size={15}/></button>
      </div>
    </div>}
  </>
}

export function Find({value, setValue, label}: {value:string, setValue:(v:string)=>void, label:string}) {
  return <label className="biz-find">
    <Search size={16} aria-hidden/>
    <input type="text" value={value} onChange={e=>setValue(e.target.value)} aria-label={label} placeholder={label}/>
    {value && <button type="button" aria-label="清空搜索" onClick={()=>setValue('')}><X size={14}/></button>}
  </label>
}

export function Segments<K extends string>({options, value, onChange, label}: {
  options: {value:K, label:string, count?:number}[]
  value:K
  onChange:(key:K)=>void
  label:string
}) {
  return <div className="biz-segments" role="group" aria-label={label}>
    {options.map(o=><button key={o.value} type="button" aria-pressed={o.value===value} onClick={()=>onChange(o.value)}>
      {o.label}{o.count!=null && <small>{o.count}</small>}
    </button>)}
  </div>
}

export function Cell({title, subtitle, icon}: {title:ReactNode, subtitle?:ReactNode, icon?:ReactNode}) {
  return <span className="biz-cell">
    {icon}
    <span className="biz-cell-label">
      <span className="biz-cell-head" title={typeof title==='string'?title:undefined}>{title}</span>
      {subtitle && <span className="biz-cell-sub" title={typeof subtitle==='string'?subtitle:undefined}>{subtitle}</span>}
    </span>
  </span>
}


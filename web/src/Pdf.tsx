import {useEffect,useRef,useState} from 'react'
import {getDocument,GlobalWorkerOptions,type PDFDocumentProxy} from 'pdfjs-dist'
import WorkerURL from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import {ChevronLeft,ChevronRight,Maximize2} from 'lucide-react'
import {Button,Spinner} from './ui'
import {previewURL} from './api'
GlobalWorkerOptions.workerSrc=WorkerURL
export default function Pdf({id,source}:{id:string;source?:string}){
  const [document,setDocument]=useState<PDFDocumentProxy>(),[error,setError]=useState(false),[page,setPage]=useState(1),[loaded,setLoaded]=useState(false)
  const canvas=useRef<HTMLCanvasElement>(null)
  useEffect(()=>{
    let live=true
    const task=getDocument({url:source||previewURL(id),maxImageSize:26000000,stopAtErrors:false,useSystemFonts:true,disableAutoFetch:true,
      disableStream:true,disableFontFace:false,enableXfa:false})
    task.promise.then(d=>{if(live)setDocument(d)}).catch(()=>{if(live)setError(true)})
    return ()=>{live=false;void task.destroy().catch(()=>{})}
  },[id,source])
  useEffect(()=>{
    if(!document||!canvas.current)return
    const el=canvas.current
    let live=true,cancel=()=>{}
    setLoaded(false)
    document.getPage(page).then(async pdfPage=>{
      if(!live)return
      const base=pdfPage.getViewport({scale:1})
      const scale=Math.min(1850/base.width,2300/base.height,3.2)
      const viewport=pdfPage.getViewport({scale})
      el.width=viewport.width;el.height=viewport.height
      const render=pdfPage.render({canvas:el,viewport})
      cancel=()=>render.cancel()
      await render.promise
      if(live)setLoaded(true)
    }).catch(()=>{if(live)setError(true)})
    return ()=>{live=false;cancel()}
  },[document,page])
  return <div className="nx-pdf">
    <div className="nx-between"><div className="nx-row">
      <Button size="sm" icon={ChevronLeft} disabled={page<=1} aria-label="前一页" onClick={()=>setPage(i=>i-1)}/>
      <span>{page} / {document?.numPages||'—'}</span>
      <Button size="sm" icon={ChevronRight} disabled={!document||page>=document.numPages} aria-label="后一页" onClick={()=>setPage(i=>i+1)}/>
    </div>
    <a rel="noopener noreferrer" target="_blank" className="nx-link" href={source||previewURL(id)}><Maximize2 size={14}/>在新窗口打开</a></div>
    {error?<div className="nx-error">该 PDF 无法直接预览，请下载原件或查看提取文本。</div>:!loaded?<div className="nx-loading"><Spinner/>正在显示第 {page} 页</div>:null}
    <canvas ref={canvas} aria-label={'原件第 '+page+' 页'} style={{display:loaded&&!error?'block':'none'}}/>
  </div>
}

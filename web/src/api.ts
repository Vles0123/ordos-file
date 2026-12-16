import type {Target, UploadResult} from './types'

export class ApiError extends Error{status:number
  constructor(status:number,msg:string){super(msg);this.status=status}
}
function error(status:number,data:any,url:string){
  if(status===401&&url!=='/login'&&url!=='/password') window.dispatchEvent(new Event('nexus:expire'))
  const detail=data?.detail
  return new ApiError(status,typeof detail==='string'?detail:status===413?'文件超过服务器限制':status===401?'请重新登录':status===403?'你没有此项权限':status===422?'请检查必填项及填写格式':status===503?'服务繁忙，请稍后重试':'操作未完成，请检查网络与服务状态')
}
export async function request<T=any>(url:string,data?:unknown,signal?:AbortSignal):Promise<T>{
  const isPost=data!==undefined, multipart=data instanceof FormData
  let response:Response
  try{
    response=await fetch('/api'+url,{
      method:isPost?'POST':'GET',
      headers:isPost?{'X-Nexus':'1',...(multipart?{}:{'Content-Type':'application/json'})}:{},
      body:!isPost?undefined:multipart?data as FormData:JSON.stringify(data),
      cache:'no-store',credentials:'same-origin',signal,
    })
  }catch(e){
    if(e instanceof Error&&e.name==='AbortError')throw e
    throw new ApiError(0,'暂时无法连接内网服务，请检查网络或启动程序')
  }
  const result=await response.json().catch(()=>null)
  if(!response.ok||result==null)throw error(response.status,result,url)
  return result as T
}
export function upload(file:File,target:Target,onProgress?:(n:number)=>void):Promise<UploadResult>{
  return new Promise((resolve,reject)=>{
    const body=new FormData()
    for(const [key,value] of Object.entries(target)) if(value) body.set(key,value)
    body.set('file',file,file.name)
    const xhr=new XMLHttpRequest()
    xhr.open('POST','/api/files')
    xhr.setRequestHeader('X-Nexus','1')
    xhr.responseType='json'
    xhr.upload.onprogress=e=>{if(e.lengthComputable)onProgress?.(Math.round(e.loaded/e.total*99))}
    xhr.onload=()=>{
      if(xhr.status<200||xhr.status>=300||!xhr.response?.version_id)reject(error(xhr.status,xhr.response,'/files'))
      else {onProgress?.(100);resolve(xhr.response)}
    }
    xhr.onerror=()=>reject(new Error('连接中断，请检查网络并重试'))
    xhr.onabort=()=>reject(new Error('上传已取消'))
    xhr.send(body)
  })
}
export const downloadURL=(versionId:string)=>'/api/versions/'+encodeURIComponent(versionId)+'/download'
export const previewURL=(versionId:string)=>'/api/versions/'+encodeURIComponent(versionId)+'/preview'
export function download(url:string){
  const a=document.createElement('a');a.href=url;a.download='';document.body.appendChild(a);a.click();a.remove()
}

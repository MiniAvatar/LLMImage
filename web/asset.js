'use strict'
;(()=>{
const packs=new Map(),recent=new Map(),pending=new Map()
const limit=16*1024*1024
let bytes=0,ranges
const parts=/^(b\/[a-f0-9]{22}\.bin)@(\d{1,9})\+(\d{1,9})$/
function store(file,data){
  if(packs.has(file))return
  bytes+=data.byteLength
  packs.set(file,data)
  while(bytes>limit&&packs.size>1){
    const key=packs.keys().next().value
    bytes-=packs.get(key).byteLength
    packs.delete(key)
  }
}
async function download(file,start,end,retry){
  const headers=ranges===false?{}:{Range:'bytes='+start+'-'+(end-1)}
  const response=await fetch(file,{headers,cache:retry?'reload':'default'})
  if(!response.ok)throw Error('无法读取图片')
  const data=await response.arrayBuffer()
  if(response.status===206){
    if(data.byteLength!==end-start||!response.headers.get('Content-Range')?.startsWith('bytes '+start+'-'+(end-1)+'/'))throw Error('资源不完整')
    ranges=true
    return {data,partial:true}
  }
  if(response.status!==200||data.byteLength<end||data.byteLength>25*1024*1024)throw Error('资源大小异常')
  ranges=false
  store(file,data)
  return {data,partial:false}
}
async function block(file,start,end,retry){
  if(retry&&packs.has(file)){
    bytes-=packs.get(file).byteLength
    packs.delete(file)
  }
  if(packs.has(file))return packs.get(file).slice(start,end)
  if(pending.has(file)){
    const cached=await pending.get(file)
    if(!cached.partial)return cached.data.slice(start,end)
  }
  const task=download(file,start,end,retry)
  if(!ranges)pending.set(file,task)
  try{
    const result=await task
    return result.partial?result.data:result.data.slice(start,end)
  }finally{
    if(pending.get(file)===task)pending.delete(file)
  }
}
async function request(code,retry=false){
  const m=parts.exec(code)
  if(!m)throw Error('无效图片地址')
  const file=m[1],start=Number(m[2]),length=Number(m[3])
  const end=start+length
  if(length<12||end>25*1024*1024)throw Error('无效图像范围')
  const raw=await block(file,start,end,retry)
  if(raw.byteLength!==length)throw Error('资源不完整')
  const view=new Uint8Array(raw,0,12)
  if(String.fromCharCode(...view.slice(0,4))!=='RIFF'||String.fromCharCode(...view.slice(8))!=='WEBP'||new DataView(raw).getUint32(4,true)+8!==length)throw Error('图片内容不完整')
  const blob=new Blob([raw],{type:'image/webp'})
  return new Promise((ok,fail)=>{
    const reader=new FileReader()
    reader.onload=()=>ok(reader.result)
    reader.onerror=fail
    reader.readAsDataURL(blob)
  })
}
function fetchImage(code,retry=false){
  if(!parts.test(code))return Promise.resolve(code)
  if(retry)recent.delete(code)
  if(recent.has(code))return recent.get(code)
  const task=request(code,retry)
  recent.set(code,task)
  task.catch(()=>recent.delete(code))
  if(recent.size>30)recent.delete(recent.keys().next().value)
  return task
}
window.llmAsset=fetchImage
const target=document.getElementById('original')
if(target){
  const show=async()=>{
    const code=location.hash.slice(1)
    const msg=document.querySelector('p')
    if(!parts.test(code)){msg.textContent='无效图片地址';return}
    try{
      target.src=await fetchImage(code)
      await target.decode()
      msg.hidden=true
      target.hidden=false
    }catch{
      msg.textContent=location.protocol==='file:'?'请通过静态服务器访问此分包，离线浏览请使用完整图库。':'图片读取失败，请刷新页面重试。'
    }
  }
  target.onclick=()=>target.classList.toggle('full')
  addEventListener('hashchange',show)
  show()
}
})()

'use strict'
;(() => {
const $ = id => document.getElementById(id)
const all = (s, base=document) => [...base.querySelectorAll(s)]
const cfg = JSON.parse($('config').textContent)
const inline = JSON.parse($('shots').textContent)
const largeScreen=matchMedia('(min-width:701px)')
const wideShots=new Set(cfg.wide||[])
const esc = value => String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const fold = text => String(text).normalize('NFKD').toLowerCase().replace(/[^a-z0-9\u3400-\u9fff]/g,'')
const num = n => n.toLocaleString('en-US')
const paths = {
  compare:'M12 3v18M8 5H4v14h4M16 5h4v14h-4', check:'m4 12 5 5L20 6',
  next:'m9 5 7 7-7 7', back:'m15 5-7 7 7 7', down:'m6 9 6 6 6-6',
  close:'m6 6 12 12M6 18 18 6', open:'M13 4h7v7M20 4 10 14M9 5H4v15h15v-6',
  expand:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',fit:'M9 4v5H4m16 0h-5V4m0 16v-5h5M4 15h5v5',
  plus:'M5 12h14M12 5v14',minus:'M5 12h14',copy:'M8 8h12v13H8zM4 15V3h11',
  save:'M12 3v12M7 10l5 5 5-5M4 15v5h16v-5', stack:'m3 8 9-5 9 5-9 5zM3 12l9 5 9-5M3 16l9 5 9-5'
}
const icon = key => `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[key]}"/></svg>`
const button=(op,label,key='',extra='',cls='')=>`<button class="${cls}" data-op="${op}" data-id="${esc(key)}" ${extra}>${label}</button>`
const tool=(op,label,key='',glyph=op,extra='')=>button(op,icon(glyph),key,`title="${label}" aria-label="${label}" ${extra}`,'icon')
const link=(url,text)=>/^https?:\/\//i.test(url || '')?`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(text)}${icon('open')}</a>`:''
const views={picks:'精选',methods:'方法主图',gallery:'图库',posters:'Poster',slides:'PPT',frequency:'频次'}
const axes={kind:'图的内容',form:'图形类型',task:'任务',venue:'会刊',year:'年份'}
const fields={task:cfg.tasks,venue:Object.fromEntries(cfg.venues.map(x=>[x,x])),year:Object.fromEntries(cfg.years.map(x=>[x,x])),kind:cfg.kinds,form:cfg.forms}
const keys=['task','venue','year','kind','form','axis','sort','q','unique']
const main=$('main'), dialog=$('viewer'), find=$('find'), notice=$('notice')
const mem=new Map(), buffer=new Map()
const papers=new Map(), cards=new Map(), basket=new Map()
const opened=new Set()
let state,revision=0,active=0,showing='',pageNo=0,order=[],visible=[],rankings=[],currentPrompt='',lastHash='',undoScroll=0,moreObserver
let timer,searchTimer,dragged=false,stream=null
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms))
function notify(s) {
  clearTimeout(timer)
  const el=notice
  ;(dialog.open?dialog:document.body).append(el)
  el.textContent=s
  el.hidden=false
  timer=setTimeout(()=>{el.hidden=true},2400)
}
window.llmIndex=(key,data)=>buffer.set(key,data)
function shard(key) {
  if(mem.has(key))return mem.get(key)
  const result=new Promise((ok,fail)=>{
    const load=again=>{
      const src=document.createElement('script')
      src.async=true
      if(key==='wide')src.fetchPriority='high'
      src.src=cfg.base+key+'.js'
      src.onload=()=>{
        src.remove()
        if(!buffer.has(key))return fail(Error('无效分片 '+key))
        const data=buffer.get(key)
        buffer.delete(key)
        if(key.startsWith('d/')||key.startsWith('q/')||key.startsWith('m/')){
          const cached=[...mem.keys()].filter(k=>k.startsWith(key.slice(0,2)))
          if(cached.length>24)mem.delete(cached[0])
        }
        ok(data)
      }
      src.onerror=()=>{
        src.remove()
        if(!again&&location.protocol!=='file:')return setTimeout(()=>load(true),380)
        fail(Error('分片读取失败 '+key))
      }
      document.head.append(src)
    }
    load(false)
  })
  mem.set(key,result)
  result.catch(()=>mem.delete(key))
  return result
}
function paper(row,idx=-1) {
  const [id,name,venue,year,tasks,count,file]=row
  if(papers.has(id)&&papers.get(id).idx===idx)return papers.get(id)
  const p={id,name,venue,year,tasks,count,file,idx}
  papers.set(id,p)
  return p
}
function card(row,idx=-1) {
  const [id,pid,no,kind,form,method,score,family,w,h,hash,cover,pages]=row
  const x={id,pid,no,kind,form,method,score,family,w,h,hash,cover,pages,idx}
  cards.set(id,x)
  return x
}
const picks=cfg.lead.map(([p,g])=>{paper(p);return card(g)})
const picked=new Map(picks.map((g,i)=>[g.id,i]))
const openings=Object.fromEntries(Object.entries(cfg.browse||{}).map(([view,ids])=>[view,new Map(ids.map((id,i)=>[id,i]))]))
let loadedPapers, loadedMethods, loadedTalks
async function loadPapers(){
  if(loadedPapers)return loadedPapers
  const rows=await shard('p')
  let offset=0
  return loadedPapers??=rows.map((row,i)=>{
    const p=paper(row,i)
    p.start=offset
    p.end=offset+=p.count
    return p
  })
}
const cardBlocks=new Map()
const hexes=Array.from({length:256},(_,i)=>i.toString(16).padStart(2,'0'))
const kindKeys=Object.keys(cfg.kinds),formKeys=Object.keys(cfg.forms)
function decodeCards(value,index,source=loadedPapers){
  if(value[0]!==2)return value.map((row,i)=>card(row,index+i))
  const [,numbers,packs,str]=value
  const raw=atob(str)
  const data=new Uint8Array(raw.length)
  for(let i=0;i<raw.length;i++)data[i]=raw.charCodeAt(i)
  const view=new DataView(data.buffer)
  const output=[]
  let n=0
  const u16=()=>{const x=view.getUint16(n,true);n+=2;return x}
  const u32=()=>{const x=view.getUint32(n,true);n+=4;return x}
  const part=()=>packs[u16()]+'@'+u32()+'+'+u32()
  while(n<data.length){
    const paper=source[u16()],number=numbers[u16()],flags=data[n++],form=formKeys[data[n++]]
    const score=view.getInt16(n,true)/10
    n+=2
    const group=u16(),w=u16(),h=u16()
    const prefix=paper.id+'-F'
    const family=group?prefix+numbers[group-1].replaceAll('.','_'):''
    let code=''
    if(flags&64)code=[part(),part()]
    else for(let i=0;i<6;i++)code+=hexes[data[n++]]
    const key=prefix+number.replaceAll('.','_')
    output.push(card([key,paper.id,number,kindKeys[flags&63],form,flags>>7,score,family,w,h,code],index+output.length))
  }
  return output
}
async function cardBlock(index){
  if(cardBlocks.has(index))return cardBlocks.get(index)
  const key='g/'+index
  const group=await shard(key)
  if(cardBlocks.has(index))return cardBlocks.get(index)
  const parsed=decodeCards(group,index*cfg.block)
  cardBlocks.set(index,parsed)
  mem.delete(key)
  return parsed
}
const phrases=new Set(cfg.terms[1])
const labels=new Set([...cfg.terms[0],...Object.values(cfg.kinds),...Object.values(cfg.forms),...Object.values(cfg.tasks)].map(fold))
const venues=new Set(cfg.venues.map(fold))
function splitTerm(word){
  if(labels.has(word))return [word]
  const terms=[]
  for(const part of word.match(/[a-z0-9]+|[\u3400-\u9fff]+/g)||[]){
    const pair=part.match(/^([a-z0-9]+)(202[4-7])$/)||part.match(/^(202[4-7])([a-z0-9]+)$/)
    if(pair&&(venues.has(pair[1])||venues.has(pair[2]))){
      terms.push(pair[1],pair[2])
    }else if(/^[a-z0-9]/.test(part)){
      terms.push(part)
    }else{
      const labelsInPart=[]
      let pos=0
      while(pos<part.length){
        let end=Math.min(pos+15,part.length)
        while(end>pos&&!labels.has(part.slice(pos,end)))end--
        if(end===pos)break
        labelsInPart.push(part.slice(pos,end))
        pos=end
      }
      if(pos===part.length)terms.push(...labelsInPart)
      else terms.push(part)
    }
  }
  return terms
}
function queryTerms(q){
  const words=q.replace(/(?:\bfig(?:ure)?\.?|图)\s*([a-z]{0,2}[.-]?[0-9]{1,3}(?:\.[0-9]+)?)(?=\s|$)/gi,' fig$1').split(/[\s,，、]+/).map(fold).filter(Boolean)
  const result=new Set()
  for(let i=0;i<words.length&&result.size<10;){
    let end=Math.min(i+7,words.length)
    while(end>i+1&&!phrases.has(words.slice(i,end).join('')))end--
    for(const term of splitTerm(words.slice(i,end).join('')))result.add(term)
    i=end
  }
  return [...result].slice(0,10)
}
const paperText=p=>p.quick??=[p.id,p.name,venue(p),...p.tasks.map(x=>cfg.tasks[x])].map(fold)
const flexible=term=>term.length>=4||/[\u3400-\u9fff]/.test(term)
const categoryText=[...Object.values(cfg.kinds),...Object.values(cfg.forms)].map(fold)
const maskCache=new Map()
function textHash(s){
  let code=-1
  for(const byte of new TextEncoder().encode(s)){
    code^=byte
    for(let i=0;i<8;i++)code=(code>>>1)^(code&1?0xedb88320:0)
  }
  return (code^-1)>>>0
}
async function textParts(term){
  if(!cfg.masks||term.length<4)return null
  if(maskCache.has(term))return maskCache.get(term)
  const [parts,stride,sizes]=cfg.masks
  const [length,width]=sizes.filter(([n])=>term.length>=n).at(-1)
  const start=sizes.reduce((s,[n,w])=>n<length?s+w/8:s,0)
  const last=term.length-length
  const words=new Set([0,Math.floor(last/2),last].map(i=>term.slice(i,i+length)))
  const matches=new Uint8Array(cfg.parts+1).fill(1)
  await Promise.all([...words].map(async word=>{
    const h=textHash(word)&(width-1)
    const pos=start+(h>>>3),bit=1<<(h&7)
    const raw=atob(await shard('m/'+pos%parts))
    if(raw.length!==stride*matches.length)throw Error('检索索引不完整')
    const offset=Math.floor(pos/parts)
    for(let i=0;i<matches.length;i++)if(!(raw.charCodeAt(i*stride+offset)&bit))matches[i]=0
  }))
  if(maskCache.size>=32)maskCache.delete(maskCache.keys().next().value)
  maskCache.set(term,matches)
  return matches
}
async function gallery(epoch){
  const {venue:source,task,year,q}=state
  const terms=queryTerms(q)
  const keys=terms.filter(term=>term.length>=3&&!term.includes('fig')&&!/^\d+$/.test(term)&&!categoryText.some(s=>s.includes(term)))
  const first=keys[0]
  const [rows,head]=await Promise.all([loadPapers(),first&&shard('q/'+bucket(first)).then(data=>{
    if(epoch===revision&&!loadedPapers&&!source&&!task&&!year&&terms.length===1){
      const hits=data['-'+first]?.[1]
      if(hits?.length){
        const index=Math.floor(hits[0]/cfg.block)
        if(!cardBlocks.has(index))shard('g/'+index).catch(()=>{})
      }
    }
    return data
  })])
  if(epoch!==revision)return []
  let wanted=rows.filter(p=>(!source||p.venue===source)&&(!task||p.tasks.includes(task))&&(!year||String(p.year)===year))
  for(const term of keys){
    const tokens=term===first?head:await shard('q/'+bucket(term))
    if(epoch!==revision)return []
    if(!tokens['-'+term]){
      const possible=await textParts(term)
      if(!possible)continue
      const text=possible[0]?await shard('text'):null
      if(epoch!==revision)return []
      wanted=wanted.filter(p=>{
        if(text?.[p.idx].includes(term)||paperText(p).some(s=>s.includes(term)))return true
        for(let j=Math.floor(p.start/cfg.block);j<=Math.floor((p.end-1)/cfg.block);j++)if(possible[j+1])return true
        return false
      })
      if(!wanted.length)return []
      continue
    }
    const [pids,fids]=tokens['-'+term].map(unpack)
    wanted=wanted.filter(p=>{
      if(pids.has(p.idx)||flexible(term)&&paperText(p).some(s=>s.includes(term)))return true
      for(let j=p.start;j<p.end;j++)if(fids.has(j))return true
      return false
    })
    if(!wanted.length)return []
  }
  const ids=new Set(wanted.map(p=>p.id))
  const parts=new Set()
  for(const p of wanted){
    for(let i=Math.floor(p.start/cfg.block);i<=Math.floor((p.end-1)/cfg.block);i++)parts.add(i)
  }
  const pages=[...parts],answer=[]
  for(let i=0;i<pages.length;i+=4){
    const group=await Promise.all(pages.slice(i,i+4).map(cardBlock))
    if(epoch!==revision)return []
    for(const block of group)for(const g of block)if(ids.has(g.pid))answer.push(g)
  }
  return answer
}
async function methods(){
  if(loadedMethods)return loadedMethods
  const rows=await shard('methods')
  return loadedMethods??=rows.map(([idx,r])=>card(r,idx))
}
const subsets=new Map()
async function subset(id){
  if(subsets.has(id))return subsets.get(id)
  const key='s/'+id
  const [titles,encoded]=await shard(key)
  if(subsets.has(id))return subsets.get(id)
  const source=[]
  for(const [idx,start,row] of titles){
    const p=source[idx]=paper(row,idx)
    p.start=start
    p.end=start+p.count
  }
  const group=decodeCards(encoded,0,source)
  let cursor=0
  for(const [idx] of titles){
    const p=source[idx]
    for(let i=p.start;i<p.end;i++)group[cursor++].idx=i
  }
  if(cursor!==group.length)throw Error('筛选索引不完整')
  subsets.set(id,group)
  if(subsets.size>5)subsets.delete(subsets.keys().next().value)
  mem.delete(key)
  return group
}
async function listings(view,epoch){
  if(isTalk(view))return talks()
  let choice
  for(const [axis,values] of Object.entries(cfg.subsets||{})){
    const hit=values[state[axis]]
    if(hit&&(!choice||hit[1]<choice[1]))choice=hit
  }
  if(choice&&view!=='picks'&&(view!=='methods'||choice[1]<=cfg.stats.methods*2)){
    const rows=await subset(choice[0])
    return view==='methods'?rows.filter(g=>g.method):rows
  }
  if(view!=='methods')return gallery(epoch)
  const [,rows]=await Promise.all([loadPapers(),methods()])
  return rows
}
async function talks(){
  if(loadedTalks)return loadedTalks
  if(!cfg.stats.posters&&!cfg.stats.slides)return []
  const [owners,rows]=await Promise.all([shard('presenters'),shard('talks')])
  for(const [idx,row] of owners)paper(row,idx)
  return loadedTalks??=rows.map(r=>card(r))
}
async function details(pid){
  if(!papers.has(pid))await loadPapers()
  if(!papers.has(pid))throw Error('找不到这篇论文')
  const result=(await shard('d/'+papers.get(pid).file))[pid]
  for(const r of [...result.figs,...result.talks])if(!cards.has(r.id))card(r.card)
  return result
}
const isTalk=v=>v==='posters'||v==='slides'
const cite=g=>g.kind==='slides'?'PPT':g.kind==='poster'?'Poster':g.no==='Project'?'作者图':'Fig. '+g.no
function imageCredit(g){
  const credit=!g.pages&&cfg.credits?.[g.pid]
  return credit?'<small class="credit">'+link(credit[1],credit[0])+'</small>':''
}
const kind=g=>cfg.kinds[g.kind]||cite(g)
const media=(g,thumb=false)=>g.pages?g.hash:Array.isArray(g.hash)?g.hash[Number(thumb)]:`media/${g.pid.slice(1,3)}/${g.id}.${g.hash}${thumb?'.t':''}.webp`
const originalURL=x=>x.startsWith('b/')?'image.html#'+x:x
function showImage(el,src,retry=false){
  if(!src.startsWith('b/')){
    el.src=src+(retry&&!src.startsWith('data:')?'?retry=1':'')
    return
  }
  window.llmAsset(src,retry).then(url=>{el.src=url}).catch(()=>el.onerror?.())
}
const venue=p=>p.venue+' '+p.year
const title=g=>papers.get(g.pid).name+' · '+cite(g)
const sourcePage=(url,n)=>url.split('#')[0]+(n?'#page='+n:'')

function decode(){
  const [key,qs='']=location.hash.slice(1).split('?')
  const params=new URLSearchParams(qs)
  const s={view:Object.hasOwn(views,key)?key:'picks'}
  for(const k of keys)s[k]=(params.get(k)||'').slice(0,160)
  for(const k in fields)if(!Object.hasOwn(fields[k],s[k]))s[k]=''
  if(!Object.hasOwn(axes,s.axis))s.axis='kind'
  if(!['high','low','mix'].includes(s.sort))s.sort=s.view==='frequency'?'high':'mix'
  if(s.view!=='gallery')s.unique=''
  if(isTalk(s.view)){
    s.kind=s.form=''
    if(!['year','venue','task'].includes(s.axis))s.axis='task'
  }
  if(s.view==='frequency'&&s.sort==='mix')s.sort='high'
  const focus=['fig','paper','compare'].find(k=>params.has(k))||''
  return {s,focus,id:(params.get(focus)||'').slice(0,90),page:Number(params.get('slide'))||0}
}
function address(s,focus='',id='',page=0){
  const q=new URLSearchParams()
  for(const k of keys){
    if(!s[k] || k==='sort'&&s.sort===(s.view==='frequency'?'high':'mix') || k==='axis'&&s.axis===(isTalk(s.view)?'task':'kind'))continue
    q.set(k,s[k])
  }
  if(focus)q.set(focus,id)
  if(page)q.set('slide',page)
  return '#'+s.view+(q.size?'?'+q:'')
}
function change(s,replace=false){
  const url=address(s)
  history[replace?'replaceState':'pushState']({},'',url)
  sync()
}
function route(name){
  const s={...state,view:name,sort:name==='frequency'?'high':'mix',axis:isTalk(name)?'task':'kind'}
  if(name==='picks')return {view:'picks'}
  if(name!=='gallery')s.unique=''
  if(isTalk(name))s.kind=s.form=''
  return s
}
function selected(s=state){return Object.keys(fields).some(k=>s[k])||s.unique||s.q}
function dropdown(k,value,first='',id=''){
  const list=k==='axis'?Object.entries(axes).filter(([v])=>!isTalk(state.view)||['task','year','venue'].includes(v)):Object.entries(fields[k])
  if(k==='year')list.reverse()
  return `<select ${id?'id="'+id+'"':''} class="${value&&k!=='axis'?'active':''}" data-key="${k}" aria-label="${k==='axis'?'频次维度':axes[k]}">${first?'<option value="">'+first+'</option>':''}${list.map(([v,t])=>`<option value="${esc(v)}" ${String(value)===v?'selected':''}>${esc(t)}</option>`).join('')}</select>`
}
function header(){
  const v=state.view, simple=v==='picks', freq=v==='frequency', group=state.sort!=='mix'
  main.dataset.view=v
  document.title='LLMImage · '+views[v]+' · 大语言模型论文图库'
  all('nav a').forEach(a=>{
    const name=a.dataset.view||a.hash.slice(1)
    a.dataset.view=name
    a.href=address(route(name))
    if(v===name)a.setAttribute('aria-current','page')
    else a.removeAttribute('aria-current')
  })
  if(find.value!==state.q)find.value=state.q
  const modes=freq?['high','low']:['mix','high','low']
  const sorts=`<div class="segment" aria-label="排序">${modes.map(k=>button('sort',{high:'高频',low:'低频',mix:'混合'}[k],k,`aria-pressed="${state.sort===k}" title="${{high:'按出现论文数从多到少',low:'按出现论文数从少到多',mix:'跨类别连续浏览'}[k]}"`)).join('')}</div>`
  $('quick').innerHTML=(simple?'':sorts)+(group&&!simple?dropdown('axis',state.axis):'')+(freq?'':dropdown('task',state.task,'全部任务'))+(group&&!simple?'':dropdown('venue',state.venue,'全部会刊')+dropdown('year',state.year,'全部年份'))
  const count=Object.keys(fields).filter(k=>state[k]).length+(state.unique?1:0)
  $('filters').classList.toggle('active',!!count)
  $('filters').querySelector('span').textContent='筛选'+(count?' '+count:'')
  $('clear').hidden=!selected()
  $('result').textContent=''
}
function closeFilters(){
  $('sheet').hidden=true
  $('filters').setAttribute('aria-expanded','false')
}
function filters(){
  if(!$('sheet').hidden)return closeFilters()
  const media=isTalk(state.view)
  const list=Object.keys(fields).filter(k=>!media||!['kind','form'].includes(k))
  if(state.sort!=='mix'&&state.view!=='picks')list.push('axis')
  $('sheet').innerHTML=`<div class="row"><h2>筛选</h2>${tool('dismiss','关闭筛选','','close')}</div>
  <div class="options">${list.map(k=>`<label>${axes[k]||'频次维度'}${dropdown(k,state[k],k==='axis'?'':'全部'+axes[k],'s-'+k)}</label>`).join('')}</div>
  <div class="row">${state.view==='gallery'?`<label class="box"><input type="checkbox" id="unique" ${state.unique?'checked':''}>每篇一张</label>`:''}
  <div class="row">${button('reset','清空')+button('apply','应用筛选','','','primary')}</div></div>`
  $('sheet').hidden=false
  $('filters').setAttribute('aria-expanded','true')
}
function fieldValue(g,k){
  const p=papers.get(g.pid)
  if(k==='task')return p.tasks
  if(k==='venue'||k==='year')return [String(p[k])]
  return [g[k]]
}
function filter(g){
  return Object.keys(fields).every(k=>!state[k]||fieldValue(g,k).includes(state[k]))
}
function bucket(s){
  let h=0
  for(const c of s.slice(0,8))h=(h*131+c.charCodeAt(0))%cfg.buckets
  return h
}
function unpack(seq){
  let last=0
  return new Set(seq.map(d=>last+=d))
}
async function search(rows,n){
  const terms=queryTerms(state.q)
  if(!terms.length)return rows
  let list=rows
  for(const term of terms){
    if(n!==revision||!list.length)return []
    if(/^fig[a-z]{0,2}\d+$/.test(term)){
      list=list.filter(g=>fold(cite(g))===term)
      continue
    }
    const data=await shard('q/'+bucket(term))
    const names=data['-'+term]
    const hits=names?names.map(unpack):[new Set(),new Set()]
    const compact=g=>flexible(term)?paperText(papers.get(g.pid)).some(t=>t.includes(term))||[g.id,cite(g),kind(g),cfg.forms[g.form]||''].some(t=>fold(t).includes(term)):fold(cite(g))===term
    const match=g=>hits[0].has(papers.get(g.pid).idx)||hits[1].has(g.idx)||compact(g)
    if(names||!flexible(term)){list=list.filter(match);continue}
    const possible=await textParts(term)
    const text=!possible||possible[0]?await shard('text'):null
    const gaps=new Map()
    for(const g of list) {
      if(text?.[papers.get(g.pid).idx].includes(term))hits[0].add(papers.get(g.pid).idx)
      else if(g.idx>=0&&!match(g)){
        const id=Math.floor(g.idx/cfg.block)
        if(possible&&!possible[id+1])continue
        if(!gaps.has(id))gaps.set(id,[])
        gaps.get(id).push(g)
      }
    }
    const groups=[...gaps]
    for(let i=0;i<groups.length;i+=4){
      if(n!==revision)return []
      await Promise.all(groups.slice(i,i+4).map(async([id,group])=>{
        const words=await shard('t/'+id)
        for(const g of group)if(words[g.idx%cfg.block].includes(term))hits[1].add(g.idx)
      }))
    }
    list=list.filter(match)
  }
  return list
}

const preview=(g,page=0)=>inline[g.id]?'data:image/webp;base64,'+inline[g.id]:media(g,true)
const compareKey=(id,n=0)=>id+(n?'@'+n:'')
const compareBtn=(g,n=0)=>{
  const key=compareKey(g.id,n||g.cover)
  const chosen=basket.has(key)
  return tool('compare',chosen?'从对比移除':'加入对比',key,chosen?'check':'compare',`aria-pressed="${chosen}"`)
}
const anchor=(g,n)=>address(state,'fig',g.id,n)
function groupRows(rows,k){
  const groups=new Map()
  for(const g of rows)for(const value of fieldValue(g,k)){
    if(!groups.has(value))groups.set(value,{key:value,name:fields[k][value],papers:new Set(),figs:[]})
    const e=groups.get(value)
    e.papers.add(g.pid)
    e.figs.push(g)
  }
  return byFrequency([...groups.values()])
}
function byFrequency(list){
  const dir=state.sort==='low'?1:-1
  return list.sort((a,b)=>dir*(a.papers.size-b.papers.size||a.figs.length-b.figs.length)||a.name.toString().localeCompare(b.name,'zh-CN'))
}
function groupsFold(rows){
  const groups=new Map(),result=[],unique=new Set()
  for(const g of rows){
    if(state.unique&&unique.has(g.pid))continue
    unique.add(g.pid)
    if(!g.family||state.unique){result.push({g});continue}
    if(!groups.has(g.family)){
      const entry={g,group:[]}
      groups.set(g.family,entry)
      result.push(entry)
    }
    const e=groups.get(g.family)
    e.group.push(g)
    if(g.id===g.family)e.g=g
  }
  return result
}
function cardHTML(g,entry={},sibling=false){
  const p=papers.get(g.pid)
  const total=entry.group?.length||0
  const hint=g.pages?(g.kind==='slides'?g.pages+' 页':'Poster'):kind(g)
  const sub=[venue(p),...g.pages?[]:[cite(g)],hint]
  const text=total>1?button('family',opened.has(g.family)?'收起':'同篇 +'+(total-1),g.family,`aria-pressed="${opened.has(g.family)}"`,'family'):''
  return `<article class="card${sibling?' sibling':''}" data-key="${g.id}"><a href="${anchor(g)}" class="picture" data-op="fig" data-id="${g.id}" aria-label="${esc(title(g))}"><img data-src="${media(g,true)}" width="${g.w}" height="${g.h}" alt="${esc(title(g))}" decoding="async"></a>${imageCredit(g)}<div class="byline"><div class="label"><a href="${address(state,'paper',p.id)}" data-op="paper" data-id="${p.id}" title="${esc(p.name)}">${esc(p.name)}</a><div class="sub">${sub.map(esc).join('<i>·</i>')}</div></div>${text}${compareBtn(g)}</div></article>`
}
function imgStart(el){
  const src=el.dataset.src
  if(!src)return
  delete el.dataset.src
  const key=el.closest('[data-key]')?.dataset.key
  const data=key&&inline[key]
  if(key===cfg.picks[0])el.fetchPriority='high'
  let attempt=0
  el.onerror=()=>{
    if(!el.isConnected)return
    if(++attempt<=2)return setTimeout(()=>showImage(el,src,attempt===2),attempt*280)
    el.parentElement.classList.add('error')
    el.replaceWith(document.createTextNode('缩略图不可用，打开原图'))
  }
  if(!data&&wideShots.has(key)&&largeScreen.matches){
    shard('wide').then(rows=>{
      Object.assign(inline,rows)
      if(el.isConnected)showImage(el,inline[key]?'data:image/webp;base64,'+inline[key]:src)
    }).catch(()=>{if(el.isConnected)showImage(el,src)})
  }else showImage(el,data?'data:image/webp;base64,'+data:src)
}
const lazy=new IntersectionObserver(entries=>{
  for(const e of entries)if(e.isIntersecting){lazy.unobserve(e.target);imgStart(e.target)}
},{rootMargin:'100px 0px'})
function images(host=main){
  all('img[data-src]',host).forEach(el=>lazy.observe(el))
}
function intro(name,count='',other=''){
  return `<div class="title"><h1>${esc(name)}</h1><span>${esc(count)}</span>${other}</div>`
}
function paintRanks(rows,compiled){
  rankings=compiled?byFrequency(compiled.map(([key,p,f])=>({key,name:fields[state.axis][key],papers:{size:p},figs:{length:f}}))):groupRows(rows,state.axis)
  const total=Math.max(1,...rankings.map(r=>r.papers.size))
  main.innerHTML=intro('出现频次',rankings.length+' 组',button('export',icon('save')+' 导出 CSV'))+`<div class="rankbox"><div class="rank"><i></i><span>${axes[state.axis]}</span><span></span><span>论文数</span><span>图数</span><span></span></div>${rankings.map((r,i)=>`<a class="rank" href="${address({...state,view:'gallery',[state.axis]:r.key,sort:'mix'})}"><i>${i+1}</i><b>${esc(r.name)}</b><em><i style="width:${100*r.papers.size/total}%"></i></em><b>${num(r.papers.size)}</b><span>${num(r.figs.length)}</span>${icon('next')}</a>`).join('')}</div>`
}
function exportRanks(){
  const rows=[[axes[state.axis],'论文数','图数'],...rankings.map(r=>[r.name,r.papers.size,r.figs.length])]
  const blob=new Blob(['\ufeff'+rows.map(r=>r.map(x=>'"'+String(x).replaceAll('"','""')+'"').join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'})
  const a=document.createElement('a')
  a.download='LLMImage-'+state.axis+'.csv'
  a.href=URL.createObjectURL(blob)
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),500)
}
function sorted(a,b){
  if(!state.q&&state.sort==='mix'&&openings[state.view]){
    const lead=openings[state.view]
    const priority=(lead.get(a.id)??900)-(lead.get(b.id)??900)
    if(priority)return priority
    if(state.view==='gallery'&&!state.unique){
      const gap=b.score-a.score+2*(b.method-a.method)+4*(Number(picked.has(b.id))-Number(picked.has(a.id)))
      if(gap)return gap
    }
  }
  return (picked.get(a.id)??900)-(picked.get(b.id)??900)||b.method-a.method||b.score-a.score||papers.get(b.pid).year-papers.get(a.pid).year||a.id.localeCompare(b.id)
}
function siteCount(){
  return num(cfg.stats.papers)+' 篇 · '+num(cfg.stats.figures)+' 图'
}
async function readBatch(s){
  const [paperRows,figureRows]=await shard(s.view+'/'+s.part)
  if(stream!==s)return []
  for(const [idx,r] of paperRows)paper(r,idx)
  s.part++
  return figureRows.map(([idx,row])=>card(row,idx))
}
function wall(rows,preserve=0){
  moreObserver?.disconnect()
  lazy.disconnect()
  const view=state.view, choice=view==='picks'
  const n=new Set(rows.map(x=>x.pid)).size
  const count=view==='methods'?num(n)+' 篇':num(n)+' 篇 · '+num(rows.length)+(view==='slides'?' 套':' 图')
  const batch=stream
  const ahead=()=>batch&&stream===batch&&batch.part<batch.total
  if(choice&&!selected())$('result').innerHTML='<a href="#gallery" title="打开图库">'+(cfg.demo?'示例 ':'全库 ')+siteCount()+'</a>'
  else $('result').textContent=batch?(view==='methods'?num(cfg.stats.methods)+' 篇':siteCount()):count
  if(!rows.length){
    main.innerHTML=`<div class="empty">没有符合条件的结果<br>${button('reset','清空筛选','','','outline')}</div>`
    return
  }
  if(view==='frequency')return paintRanks(rows)
  const raw=choice||batch?rows:rows.slice().sort(sorted)
  let entries=[]
  let head=''
  const compose=(group,caption='')=>{
    const folded=groupsFold(group)
    if(!folded.length)return
    if(caption)entries.push({caption})
    for(const entry of folded){
      entries.push(entry)
      if(entry.group&&opened.has(entry.g.family)){
        for(const g of entry.group)if(g.id!==entry.g.id)entries.push({g,sibling:true})
      }
    }
  }
  if(choice){
    const methods=raw.filter(g=>g.method)
    const other=raw.filter(g=>!g.method)
    if(methods.length){
      head=intro('方法主图',methods.length+' 张',other.length?button('analysis','实验与分析 '+other.length+icon('down')):'')
      compose(methods)
    }
    if(other.length)compose(other,`<div class="title" id="analysis"><h2>实验与分析</h2><span>${other.length} 张</span></div>`)
  }else if(state.sort==='mix'){
    const note=''
    const uniqueBtn=view==='gallery'?button('unique',icon('stack')+' 每篇一张','',`aria-pressed="${!!state.unique}"`):''
    head=intro(view==='posters'?'Poster':view==='slides'?'PPT':view==='methods'?'方法主图':cfg.demo?'示例图库':'完整图库',note,uniqueBtn)
    compose(raw)
  }else{
    const shown=new Set()
    const grouped=new Map()
    if(!state.unique)for(const g of raw)if(g.family){
      if(!grouped.has(g.family))grouped.set(g.family,[])
      grouped.get(g.family).push(g)
    }
    for(const r of groupRows(raw,state.axis)){
      const some=[]
      for(const g of r.figs){
        if(shown.has(g.id)||state.unique&&shown.has(g.pid))continue
        for(const x of grouped.get(g.family)||[g]){
          some.push(x)
          shown.add(x.id)
        }
        if(state.unique)shown.add(g.pid)
      }
      compose(some,`<div class="title"><h2>${esc(r.name)}</h2><span>${num(r.papers.size)} 篇 · ${num(r.figs.length)} ${isTalk(view)&&view==='slides'?'套':'图'}</span></div>`)
    }
  }

  order=entries.filter(x=>x.g).map(x=>x.g)
  main.innerHTML=head+'<div id="wall" class="wall"></div><div id="more" class="load" hidden><button class="outline">加载更多</button></div>'
  let through=0,busy=false
  const host=$('wall'),more=$('more')
  const add=async(size=36)=>{
    if(busy||!host.isConnected)return
    if(through+size>entries.length&&ahead()){
      busy=true
      more.querySelector('button').textContent='载入中…'
      try{
        const page=await readBatch(batch)
        if(!host.isConnected||stream!==batch)return
        const start=entries.length
        rows.push(...page)
        compose(page)
        order.push(...entries.slice(start).filter(x=>x.g).map(x=>x.g))
      }catch{
        more.querySelector('button').textContent='加载失败，点击重试'
        return
      }finally{busy=false}
      more.querySelector('button').textContent='加载更多'
    }
    const part=entries.slice(through,through+size)
    through+=part.length
    host.insertAdjacentHTML('beforeend',part.map(e=>e.caption||cardHTML(e.g,e,e.sibling)).join(''))
    images(host)
    more.hidden=through>=entries.length&&!ahead()
    if(more.hidden)moreObserver?.disconnect()
  }
  if(batch)batch.forward=()=>add(entries.length-through+36)
  moreObserver=new IntersectionObserver(list=>{
    if(list.some(e=>e.isIntersecting))add()
  },{rootMargin:'550px'})
  $('more').onclick=()=>add()
  add(Math.max(preserve,choice?54:36))
  if(!$('more').hidden)moreObserver.observe($('more'))
}
async function paint(){
  const epoch=++revision
  stream=null
  moreObserver?.disconnect()
  header()
  const v=state.view
  if(v==='picks'&&!state.q){
    visible=picks.filter(filter)
    wall(visible)
    performance.mark('llmimage-picks')
    return
  }
  const loader=document.createElement('div')
  loader.className='progress'
  document.body.append(loader)
  try{
    if(v==='frequency'&&!selected()){
      const data=await shard('frequency')
      if(epoch!==revision)return
      $('result').textContent=siteCount()
      visible=order=[]
      paintRanks([],data[state.axis])
      return
    }
    if(cfg.chunks[v]?.[0]&&state.sort==='mix'&&!selected()){
      const batch=stream={view:v,part:0,total:cfg.chunks[v][0]}
      const page=await readBatch(batch)
      if(epoch!==revision)return
      visible=page
      wall(visible)
      return
    }
    let rows=await listings(v,epoch)
    if(epoch!==revision)return
    if(isTalk(v))rows=rows.filter(g=>g.kind===(v==='slides'?'slides':'poster'))
    if(v==='picks')rows=picks.map(item=>cards.get(item.id))
    const matching=await search(rows.filter(filter),epoch)
    if(epoch!==revision)return
    visible=matching
    wall(visible)
  }catch(e){
    if(epoch===revision)main.innerHTML=`<div class="empty">${esc(e.message)}<br>${button('retry','重试','','','outline')}</div>`
  }finally{loader.remove()}
}
function modal(head,body,nav=''){
  if(notice.parentElement===dialog){notice.hidden=true;document.body.append(notice)}
  all('img[data-src]',dialog).forEach(el=>lazy.unobserve(el))
  dialog.innerHTML=`<div class="dialog-head"><h1 id="heading">${esc(head)}</h1>${nav}${tool('close','关闭')}</div>`+body
  if(!dialog.open){dialog.showModal();dialog.querySelector('[data-op="close"]').focus({preventScroll:true})}
}
function close(){
  if(history.state?.overlay)history.back()
  else {
    history.replaceState({},'',address(state))
    sync()
  }
}
function open(focus,id,page=0,replace=false){
  const was=history.state?.overlay
  history[replace||dialog.open?'replaceState':'pushState']({overlay:was||!dialog.open},'',address(state,focus,id,page))
  sync()
}
function track(g){
  const idx=order.findIndex(x=>x.id===g.id)
  if(idx<0||order.length<2)return ''
  const size=stream?cfg.chunks[stream.view][1]+(opened.size?order.length-new Set(order.map(x=>x.family||x.id)).size:0):order.length
  return tool('prev','上一张','','back',idx?'':'disabled')+`<small>${num(idx+1)} / ${num(size)}</small>`+tool('next','下一张','','next',idx<size-1?'':'disabled')+'<span class="divider"></span>'
}
async function move(dir){
  const idx=order.findIndex(g=>g.id===showing)
  const before=showing
  if(idx>=0&&dir===1&&!order[idx+1]&&stream?.part<stream?.total){
    await stream.forward()
    if(before!==showing)return
    if(!order[idx+1])return notify('下一组尚未加载，请重试')
  }
  if(idx!==-1&&order[idx+dir])open('fig',order[idx+dir].id,0,true)
}
function byAuthors(p){
  return p.authors.map(a=>esc(a)+(p.author_variants?.[a]?'（出版目录作 '+esc(p.author_variants[a])+'）':'')).join(', ')
}
function paperLinks(p,g,r,n){
  const now=r?.pages?.length
  const url=p.artwork||sourcePage(p.pdf,!now&&r?.page?r.startPage||r.page:0)
  const span=r?.startPage?r.startPage+'–'+r.page:r?.page
  const links=[link(p.source,'论文出处'),link(url,p.artwork?'作者原图':now||!r?'论文 PDF':(p.version==='author'?'作者稿第 ':'原文第 ')+span+' 页')]
  if(p.author_page)links.push(link(p.author_page,'作者主页'))
  if(p.publication_year&&Number(p.publication_year)!==Number(p.year)&&p.evidence&&p.evidence!==p.source)links.push(link(p.evidence,'会期依据'))
  if(p.repo&&typeof p.repo==='string')links.push(link(p.repo,'作者项目'))
  for(const v of p.versions||[])links.push(link(v.source,venue(v)+' 版本'))
  if(now)links.push(link(r.evidence,'材料出处'),link(sourcePage(r.url,n),'原始文件'))
  if(now&&r.alternate)links.push(link(r.alternate,'另一公开版本'))
  if(p.credit&&!now)links.push(link(p.credit[1],p.credit[0]))
  if(g)links.push(`<a href="${esc(originalURL(now?r.pages[n-1].src:media(g)))}" target="_blank" rel="noopener">打开原图${icon('open')}</a>`)
  return '<div class="refs">'+links.join('')+'</div>'
}
function chips(p,g){
  const tag=(key,value)=>button('filter',esc(fields[key][value]),key+'/'+value)
  return '<div class="chips">'+(g&&!g.pages?tag('kind',g.kind)+tag('form',g.form):'')+p.tasks.map(k=>tag('task',k)).join('')+'</div>'
}
function paperView(doc){
  const p=doc.p
  const items=[...doc.figs,...doc.talks].map(r=>cards.get(r.id))
  modal(venue(p)+' · '+doc.figs.length+' 张图',`<div class="paper"><h2>${esc(p.title)}</h2><p class="authors">${byAuthors(p)}</p>${paperLinks(p)}${chips(p)}<div class="wall">${items.map(g=>cardHTML(g)).join('')}</div></div>`)
  images(dialog)
}
const instructions={
  flow:'将模块按阶段对齐，先画贯穿各阶段的主路径，再安排分支和反馈线，标出数据与控制信号的区别。',
  block:'先区分模型层、可训练模块和冻结模块，再对齐输入输出与张量维度。按真实连接关系安排箭头与重复标记。',
  tree:'从根节点出发沿阅读方向排布层次。保留父子关系，用节点形状、边样式和图例区分分支。',
  grid:'保留矩阵的行列顺序、分组边界和色标位置。共享色标时统一范围，零点和缺失值单独编码。',
  line:'按真实取值排布坐标轴，复现线宽、线型、采样标记和区间透明度，图例放在数据稀疏处。',
  dots:'用真实投影坐标，区分点的大小、边线和透明度，保留簇间距。只标注数据中存在的代表样本。',
  bar:'各横轴组别使用一致的柱宽、组距和排序，标出单位与基线。仅在有真实测量时添加误差条。',
  radial:'保留圆心、小类顺序和径向层级。扇区按真实占比分配角度，多圈时标清层级与分母，错开外侧引线和数字。',
  sankey:'按阶段对齐节点，用数据量决定流带宽度。优先减少交叉，分支与汇合处核对总量。标签放在节点旁，保持色彩映射和流带透明度一致。',
  area:'沿横轴统一采样与基线，按真实数值绘制色带厚度。区分堆叠总量与百分比，用邻近标注说明代表性变化。',
  box:'按组对齐中位数、上下四分位与须线，明确离群点规则。分组比较时保持刻度和样本标记一致。',
  violin:'统一核密度估计和宽度归一化规则，沿同一数值轴排列对称轮廓，标出中位数与分位区间。只使用提供的样本。',
  density:'按提供的样本估计分布，使用一致的带宽规则。对齐密度曲线或等高线，标明坐标范围与层级，重叠区使用透明填色。',
  wordcloud:'用原始词频或指定权重映射字号，色相表示类别。按参考图的外轮廓、方向和留白排字，检查边缘字形与词间碰撞。',
  treemap:'按层级嵌套矩形，让面积对应真实数值，父级总量与子项之和一致。保留组间留白与边界，过小的区域用外置标签。颜色若编码第二个变量，须标出色标。',
  distribution:'对齐分组刻度与分箱边界，清楚标记样本量和统计量。若有密度曲线，请说明其真实估计方式。',
  dialog:'先定义各角色各自的对齐位置与色块，再安排轮次、换行、关键词高亮和输入输出标记。',
  panels:'对齐子图边缘、分面编号、共享坐标与图例，保留各分面间具有比较意义的留白。',
  images:'按示例和方法对齐行列，保持同例的视角、裁切和尺度一致。图像素材仅使用我提供的内容。',
  diagram:'沿原图的阅读顺序组织概念和关系，匹配分区、箭头、图标尺寸以及留白。',
  plot:'比对坐标范围、单位、数据点、图例与统计口径，按真实数据重算所有几何位置。'
}

function geometry(r,colors){
  if(!r.layout)return ''
  const [xs,ys,stops]=r.layout
  const marks=arr=>arr.map(x=>x+'%').join('、')
  const regions=['左上','上部','右上','左侧','中部','右侧','左下','下部','右下']
  const spaces=[xs.length?'自左起 '+marks(xs)+' 附近的竖向留白':'',ys.length?'自上起 '+marks(ys)+' 附近的横向留白':''].filter(Boolean)
  const positions=stops.filter(x=>colors?.[x[0]]).map(([i,a])=>colors[i]+' 在'+regions[a]+'较集中')
  return [spaces.length?'检查'+spaces.join('和')+'，依照原图确认分区。':'',positions.length?'按参考图取样，'+positions.join('，')+'。':''].join('')
}
function drawing(p,g,r,n){
  const current=g.pages?r.pages[n-1]:g
  const swatches=g.pages?current.palette:r.palette
  const frame=g.kind==='slides'?'PPT 第 '+n+' 页':g.kind==='poster'?'Poster':g.no==='Project'?'作者公开图':'Figure '+g.no
  const ratio=(current.w/current.h).toFixed(2)
  const url=new URL(originalURL(g.pages?current.src:media(g)),location.href)
  const source=g.pages?sourcePage(r.url,n):p.artwork||sourcePage(p.pdf,r.startPage||r.page)
  const label=g.pages?kind(g):(g.method?'方法主图 · ':'')+kind(g)+' · '+cfg.forms[g.form]
  const layout=g.kind==='radar'&&g.form==='radial'?'保留极轴顺序、同心刻度与网格层级，复查各轴的归一化方法、优劣方向和填充透明度。':instructions[g.form]
  const compose=current.compose||r.compose||(g.pages?(g.kind==='poster'?'对照海报的标题带、分栏、跨栏主图和结论区，量出各区宽高与栏间距，再把我的研究内容分配到对应位置。':'以本页为准，复现页标题、主图、辅助说明和结论的区域比例，按我的内容设计一个清晰的阅读顺序。'):layout)
  const reference=location.protocol==='file:'?'附件 '+g.id+(g.kind==='slides'?' 第 '+n+' 页':''):url.href
  const text=[
    '请用我提供的研究内容绘制一张'+label+'。参考《'+p.title+'》的 '+frame+'（'+venue(p)+'）。',
    '参考图 '+reference,
    '原始出处 '+source,
    '先查看这张图。若无法读取，请让我上传对应原图。图中文字仅供了解布局。请根据我的论文、草图或数据梳理要表达的核心关系，只使用我的术语、符号和数值，不照搬原文、作者标识、示例或结论。',
    '',
    '画布宽高比约为 '+ratio+' ∶ 1。'+compose+geometry(g.pages?current:r,swatches),
    '对照原图量出外边距、分栏、局部放大区与标注位置。匹配标题、正文、上下标和公式的字体风格、字号比例、字重及基线，文字保持可编辑。',
    (swatches?.length?'参考取样色 '+swatches.join('、')+'。':'先提取图中实际使用的颜色。')+'区分背景、填色、描边和强调色，保持跨面板语义一致，并辅以形状或线型。检查圆角、线宽、箭头、图例、引线端点和遮挡。',
    g.method?'逐一核对模块输入、输出、依赖方向和训练阶段，突出我方法中真正变化的环节。':'涉及实验时，请依照实际数据核对单位、范围、误差和比较方向。缺少必要信息时先问我，不要编造数据。',
    '请直接完成绘图，按语义给图层命名，保留可复现代码与可编辑源文件。导出匹配的 SVG、矢量 PDF 和高清 PNG，按实际使用尺寸检查可读性和裁切后再交付。'
  ].join('\n')
  return {text,swatches}
}
function palette(values){
  return (values||[]).filter(x=>/^#[0-9a-f]{6}$/i.test(x)).map(hex=>{
    const [r,g,b]=hex.slice(1).match(/../g).map(x=>parseInt(x,16))
    const ink=.299*r+.587*g+.114*b>150?'#11182b':'white'
    return button('color',hex,hex,`style="--color:${hex};--text:${ink}" title="复制 ${hex}"`)
  }).join('')
}
function caption(text){
  if(!text)return ''
  if(text.length<=190)return '<p class="caption">'+esc(text)+'</p>'
  const end=[...text.slice(0,176).matchAll(/[.!?。](?=\s+[A-Z(\[])/g)].find(m=>m.index>24&&!/\b(?:Fig|Eq|vs|e\.g|i\.e)$/.test(text.slice(0,m.index)))
  const excerpt=end?text.slice(0,end.index+1):text.slice(0,134).replace(/\s+\S*$/,'')+'…'
  return '<details class="caption"><summary><span>'+esc(excerpt)+'</span><small>展开图注</small><small>收起图注</small></summary><p>'+esc(text)+'</p></details>'
}
function figureView(doc,g,n){
  const r=[...doc.figs,...doc.talks].find(x=>x.id===g.id)
  const p=doc.p,deck=g.kind==='slides'
  n=pageNo=g.pages?Math.max(1,Math.min(g.pages,Math.trunc(n)||g.cover)):0
  const page=g.pages?r.pages[n-1]:null
  const high=page?.src||media(g)
  const low=page?.thumb||preview(g)
  const more=deck?`<div class="pages">${tool('page-back','上一页','','back',n>1?'':'disabled')}<input type="number" id="slide" min="1" max="${g.pages}" aria-label="幻灯片页码" value="${n}"><small>/ ${g.pages}</small>${tool('page-next','下一页','','next',n<g.pages?'':'disabled')}</div>`:''
  const related=[...doc.figs,...doc.talks].map(q=>cards.get(q.id))
  const {text,swatches}=drawing(p,g,r,n)
  currentPrompt=text
  const side=`<aside><div class="source">${esc(venue(p))} · ${esc(cite(g))}${g.method?' · 方法主图':''}${deck?' · 第 '+n+' 页':''}</div>
    <h2>${esc(p.title)}</h2><p class="authors">${byAuthors(p)}</p>${paperLinks(p,g,r,n)}
    ${chips(p,g)}${caption(r.caption)}${r.sourceNote?'<p class="source-note">'+esc(r.sourceNote)+'</p>':''}
    <div class="prompt">
      <div class="color">${palette(swatches)}</div>
      <div class="row">${button('prompt',icon('copy')+'复制绘图 Prompt','','','primary')}${compareBtn(g,n)}</div>
      <details><summary>查看 Prompt</summary><textarea readonly aria-label="绘图 Prompt">${esc(text)}</textarea></details>
    </div>
    <div class="same-bar"><b>同篇图文</b>${button('paper','查看全部 '+related.length+icon('next'),p.id)}</div>
    <div class="same">${related.map(x=>button('fig',`<img data-src="${media(x,true)}" alt="${esc(cite(x))}">${esc(cite(x))}`,x.id,x.id===g.id?'aria-current="true"':'')).join('')}</div>
    <p class="rights">图像版权归原作者及相应权利人所有。</p>
  </aside>`
  modal(cite(g)+' · '+p.alias,`<div class="viewer"><div class="canvas"><div class="stage" id="stage"><img alt="${esc(title(g))}"></div>
      <div class="zoom">${more}${tool('minus','缩小')}${button('resetzoom','100%','','id="percent" title="恢复原始视图"','pct')}${tool('plus','放大')}${tool('full','切换大图','',dialog.classList.contains('full')?'fit':'expand')}</div>
    </div>${side}</div>`,track(g))
  bindImage($('stage'),high,low)
  images(dialog)
  const cur=dialog.querySelector('.same [aria-current]')
  if(cur)cur.parentElement.scrollLeft=Math.max(0,cur.offsetLeft-cur.parentElement.offsetLeft-cur.parentElement.clientWidth*.35)
}
let zoomTo=()=>{}
function bindImage(stage,src,backup,comparison=false){
  const im=stage.querySelector('img')
  let scale=1,x=0,y=0,points=new Map(),moved=0,start=null,span=0,swipe=0
  const update=(factor,cx=0,cy=0)=>{
    const next=Math.max(1,Math.min(7,factor))
    x=cx-(cx-x)*next/scale
    y=cy-(cy-y)*next/scale
    scale=next
    const bounded=(delta,size)=>Math.sign(delta)*Math.min(Math.abs(delta),size*(scale-1)/2)
    x=bounded(x,stage.clientWidth)
    y=bounded(y,stage.clientHeight)
    im.style.transform=`translate(${x}px,${y}px) scale(${scale})`
    stage.dataset.scale=String(scale>1)
    if(!comparison&&$('percent'))$('percent').textContent=Math.round(scale*100)+'%'
  }
  if(!comparison)zoomTo=by=>update(by?scale*by:1)
  const high=new Image()
  let retry=0
  let ready=false
  if(backup.startsWith('b/')){
    window.llmAsset(backup).then(url=>{if(!ready&&stage.isConnected)im.src=url}).catch(()=>{})
  }else im.src=backup
  high.onload=()=>{ready=true;if(stage.isConnected)im.src=high.src}
  high.onerror=()=>{
    if(!stage.isConnected)return
    if(retry++===0)return setTimeout(()=>{if(stage.isConnected)showImage(high,src,true)},450)
    stage.insertAdjacentHTML('beforeend','<span class="error">高清图加载失败，已保留预览图</span>')
  }
  showImage(high,src)
  const offset=e=>{
    const box=stage.getBoundingClientRect()
    return [e.clientX-box.left-box.width/2,e.clientY-box.top-box.height/2]
  }
  stage.onwheel=e=>{
    e.preventDefault()
    update(scale*(e.deltaY<0?1.19:1/1.19),...offset(e))
  }
  const distance=()=>{
    const [a,b]=[...points.values()]
    return Math.hypot(a[0]-b[0],a[1]-b[1])
  }
  stage.onpointerdown=e=>{
    if(e.button!==0)return
    stage.setPointerCapture(e.pointerId)
    points.set(e.pointerId,offset(e))
    if(points.size===1){start=offset(e);moved=0;swipe=0}
    if(points.size===2){span=distance();moved=100}
  }

  stage.onpointermove=e=>{
    const prev=points.get(e.pointerId)
    if(!prev)return
    const cur=offset(e)
    points.set(e.pointerId,cur)
    if(points.size===2){
      const d=distance()
      const [a,b]=[...points.values()]
      if(span>2)update(scale*d/span,(a[0]+b[0])/2,(a[1]+b[1])/2)
      span=d
      return
    }
    moved+=Math.hypot(cur[0]-prev[0],cur[1]-prev[1])
    if(scale>1){x+=cur[0]-prev[0];y+=cur[1]-prev[1];update(scale)}
    else if(e.pointerType!=='mouse'&&!comparison&&!span&&Math.abs(cur[1]-start[1])<55)swipe=cur[0]-start[0]
  }
  stage.onpointerup=e=>{
    if(!points.delete(e.pointerId)||points.size)return
    if(moved<6)update(scale>1?1:2.2,...offset(e))
    else if(!span&&Math.abs(swipe)>70){
      const dir=swipe>0?-1:1
      if(cards.get(showing)?.kind==='slides')slide(dir)
      else move(dir)
    }
    span=0
  }
  stage.onpointercancel=()=>{points.clear();span=0;swipe=0}
}
function slide(by,to=0){
  const g=cards.get(showing)
  if(g?.kind!=='slides')return
  const n=Math.max(1,Math.min(g.pages,Math.round(to||pageNo+by)))
  if(n!==pageNo)open('fig',g.id,n,true)
  else if($('slide'))$('slide').value=n
}
async function toggleCompare(key){
  if(basket.has(key))basket.delete(key)
  else{
    if(basket.size>=4)return notify('最多同时对比 4 张图')
    const [id,no]=key.split('@')
    const g=cards.get(id)
    if(!g)return
    const entry={g,n:Number(no)||g.cover||0,mini:preview(g)}
    basket.set(key,entry)
    if(g.pages&&entry.n!==g.cover){
      details(g.pid).then(doc=>{
        const page=doc.talks.find(x=>x.id===g.id)?.pages[entry.n-1]
        if(page&&basket.get(key)===entry){entry.mini=page.thumb;refreshTray()}
      }).catch(()=>{})
    }
    if(dialog.open)notify('已加入对比 · '+basket.size+' 张')
  }
  refreshTray()
}
function refreshTray(){
  all('button[data-op=compare]').forEach(b=>{
    const checked=basket.has(b.dataset.id)
    b.setAttribute('aria-pressed',checked)
    b.title=checked?'从对比移除':'加入对比'
    b.setAttribute('aria-label',b.title)
    b.innerHTML=icon(checked?'check':'compare')
  })
  $('tray').hidden=!basket.size
  $('tray').innerHTML=[...basket].map(([key,{g,mini,n}])=>button('remove',`<img data-src="${mini}" alt="${esc(title(g))}${g.kind==='slides'?' 第 '+n+' 页':''}">`,key,'title="从对比移除"','mini')).join('')+button('compare-open','对比 '+basket.size,'',basket.size<2?'disabled':'','primary')+tool('empty','清空对比','','close')
  all('img[data-src]',$('tray')).forEach(imgStart)
}
async function compareView(epoch){
  if(basket.size<2)return close()
  const list=await Promise.all([...basket.values()].map(async({g,n})=>{
    const d=await details(g.pid)
    const r=[...d.figs,...d.talks].find(x=>x.id===g.id)
    const page=g.pages?r.pages[n-1]:null
    return {g,n,r,src:page?.src||media(g),mini:page?.thumb||preview(g),colors:page?.palette||r.palette}
  }))
  if(epoch!==active)return
  modal('图片对比 · '+list.length,`<div class="compare">${list.map(({g,n,mini,colors})=>`<article><div class="stage"><img alt="${esc(title(g))}"></div>${imageCredit(g)}<div class="byline"><div class="label"><a href="${anchor(g,n)}" data-op="fig" data-id="${g.id}" data-page="${n}">${esc(title(g))}${g.kind==='slides'?' '+n:''}</a><small>${esc(venue(papers.get(g.pid)))}</small></div><div class="row">${colors.map(c=>`<i class="swatch" style="background:${esc(c)}" title="${esc(c)}"></i>`).join('')}</div></div></article>`).join('')}</div>`)
  all('.compare .stage',dialog).forEach((s,i)=>bindImage(s,list[i].src,list[i].mini,true))
}
async function copy(text){
  if(navigator.clipboard&&window.isSecureContext){
    try{await navigator.clipboard.writeText(text);return true}catch{}
  }
  const t=document.createElement('textarea')
  t.value=text
  t.style.cssText='position:fixed;top:0;left:0;opacity:0;width:2px;height:2px;'
  ;(dialog.open?dialog:document.body).append(t)
  t.focus({preventScroll:true})
  t.select()
  let ok=false
  try{ok=document.execCommand('copy')}catch{}
  t.remove()
  return ok
}
async function sync(){
  const {s,focus,id,page}=decode()
  const hash=address(s),epoch=++active
  closeFilters()
  if(!focus&&dialog.open){dialog.close();dialog.classList.remove('full')}
  if(hash!==lastHash){
    lastHash=hash
    opened.clear()
    state=s
    window.scrollTo(0,0)
    await paint()
    if(epoch!==active)return
  }
  showing=''
  if(!focus)return
  if(focus!=='fig')dialog.classList.remove('full')
  try{
    if(focus==='compare')return await compareView(epoch)
    const pid=focus==='paper'?id:id.startsWith('talk-')?id.split('-')[1]:id.split('-')[0]
    const doc=await details(pid)
    if(epoch!==active)return
    if(focus==='paper')return paperView(doc)
    const g=cards.get(id)
    if(!g)throw Error('找不到这张图')
    showing=id
    figureView(doc,g,page)
  }catch(e){
    if(epoch===active)modal('加载失败',`<div class="empty">${esc(e.message)}<br>${button('sync','重试','','','outline')}</div>`)
  }
}

function doSearch(){
  clearTimeout(searchTimer)
  const q=find.value.trim()
  if(q===state.q)return
  change({...state,view:q&&state.view==='picks'?'gallery':state.view,q},true)
}
function updateFilter(changes){
  let s={...state,...changes}
  if(state.view==='picks'&&selected(s))s.view='gallery'
  change(s)
}
document.addEventListener('click',async e=>{
  const trigger=e.target.closest('[data-op]')
  if(!e.target.closest('#sheet,#filters'))closeFilters()
  if(!trigger)return
  if(trigger.tagName==='A'&&(e.metaKey||e.ctrlKey||e.shiftKey||e.altKey))return
  e.preventDefault()
  const {op,id,page}=trigger.dataset
  switch(op){
    case 'filters':filters();break
    case 'dismiss':closeFilters();break
    case 'reset':change({view:state.view});break
    case 'apply':{
      const params={unique:$('unique')?.checked?'1':''}
      all('select',$('sheet')).forEach(el=>{params[el.dataset.key]=el.value})
      updateFilter(params)
      break
    }
    case 'unique':change({...state,unique:state.unique?'':'1'});break
    case 'sort':change({...state,sort:id});break
    case 'top':window.scrollTo({top:0,behavior:'smooth'});break
    case 'analysis':$('analysis')?.scrollIntoView({behavior:'smooth',block:'start'});break
    case 'retry':paint();break
    case 'sync':sync();break
    case 'export':exportRanks();break
    case 'family':{
      const y=trigger.getBoundingClientRect().top
      if(opened.has(id))opened.delete(id)
      else opened.add(id)
      wall(visible,$('wall').childElementCount+30)
      const next=main.querySelector(`[data-op=family][data-id="${id}"]`)
      if(next){next.focus({preventScroll:true});scrollBy(0,next.getBoundingClientRect().top-y)}
      break
    }
    case 'filter':{
      const [k,value]=id.split('/')
      change({view:'gallery',[k]:value})
      break
    }
    case 'paper':open('paper',id);break
    case 'fig':open('fig',id,Number(page)||0);break
    case 'next':move(1);break
    case 'prev':move(-1);break
    case 'page-next':slide(1);break
    case 'page-back':slide(-1);break
    case 'close':close();break
    case 'minus':zoomTo(1/1.3);break
    case 'plus':zoomTo(1.3);break
    case 'resetzoom':zoomTo(0);break
    case 'full':{
      const full=dialog.classList.toggle('full')
      trigger.innerHTML=icon(full?'fit':'expand')
      zoomTo(0)
      break
    }
    case 'compare':case 'remove':toggleCompare(id);break
    case 'compare-open':open('compare','1');break
    case 'empty':basket.clear();refreshTray();break
    case 'color':notify(await copy(id)?'已复制 '+id:id);break
    case 'prompt':{
      const text=currentPrompt
      if(await copy(text))notify('已复制绘图 Prompt')
      else{
        const target=dialog.querySelector('.prompt details')
        target.open=true
        target.querySelector('textarea').select()
        notify('请手动复制选中的提示词')
      }
      break
    }
  }
})
window.addEventListener('hashchange',sync)
window.addEventListener('popstate',sync)
document.addEventListener('change',e=>{
  const el=e.target
  if(el.matches('#quick select'))updateFilter({[el.dataset.key]:el.value})
  if(el.id==='slide')slide(0,Number(el.value))
})
find.addEventListener('input',e=>{
  clearTimeout(searchTimer)
  if(!e.isComposing)searchTimer=setTimeout(doSearch,300)
})
find.addEventListener('search',doSearch)
dialog.addEventListener('cancel',e=>{e.preventDefault();close()})
dialog.addEventListener('click',e=>{if(e.target===dialog)close()})
document.addEventListener('keydown',e=>{
  if(e.isComposing||e.ctrlKey||e.metaKey||e.altKey)return
  if(e.target.matches('input,select,textarea')){
    if(e.key==='Enter'&&e.target===find){doSearch();find.blur()}
    if(e.key==='Enter'&&e.target.id==='slide')slide(0,Number(e.target.value))
    return
  }
  if(!dialog.open){
    if(e.key==='/'){e.preventDefault();find.focus()}
    if(e.key==='Escape')closeFilters()
    return
  }
  if(!showing)return
  if(['ArrowRight','ArrowLeft'].includes(e.key)){
    e.preventDefault()
    const dir=e.key==='ArrowRight'?1:-1
    if(cards.get(showing)?.kind==='slides'&&!e.shiftKey)slide(dir)
    else move(dir)
  }
  if(e.key==='+'||e.key==='=')zoomTo(1.3)
  if(e.key==='-')zoomTo(1/1.3)
  if(e.key==='0')zoomTo(0)
})
window.addEventListener('scroll',()=>{$('top').hidden=scrollY<850},{passive:true})
sync()
})()

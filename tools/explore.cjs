const fs=require('node:fs')
const path=require('node:path')
const {pathToFileURL}=require('node:url')
const {chromium}=require('playwright')
const root=path.resolve(__dirname,'..')
const label=process.argv[2]||'browse'
if(!/^[A-Za-z0-9_-]+$/.test(label))throw Error(label)
const target=process.argv[3]||'http://127.0.0.1:18946/'
const cold=Number(process.argv[4]||0)
const flags=new Set(process.argv.filter(v=>v.startsWith('--')))
const staging=target==='stage'
const base=staging?'http://127.0.0.1:18947/':target.startsWith('http')?target:pathToFileURL(path.resolve(target,'index.html')).href
const out=path.join(root,'review',label)
fs.mkdirSync(out,{recursive:true})
const report={base,stamp:new Date().toISOString(),errors:[],runs:[]}
let done=()=>{}
if(staging){
  process.argv=[process.argv[0],process.argv[1],process.argv[5],'18947',...flags]
  done=require('./serve.cjs')
}
const write=()=>fs.writeFileSync(path.join(out,'explore.json'),JSON.stringify(report,null,2))
const pause=ms=>new Promise(r=>setTimeout(r,ms))
async function profile(browser,name,width,height,mode='browse',n=0){
  const mobile=width<720
  const ctx=await browser.newContext({viewport:{width,height},deviceScaleFactor:mobile?2:1,locale:'zh-CN',isMobile:mobile,hasTouch:mobile,reducedMotion:'reduce',acceptDownloads:true})
  const tab=await ctx.newPage()
  tab.setDefaultTimeout(30000)
  const run={name,width,height,mode,n,steps:[]}
  report.runs.push(run)
  let count=0,bytes=0
  tab.on('response',r=>{if(r.status()>=400)report.errors.push([name,r.status(),r.url()])})
  tab.on('pageerror',e=>report.errors.push([name,String(e.stack||e).slice(0,500)]))
  const cdp=await ctx.newCDPSession(tab)
  await cdp.send('Network.enable')
  cdp.on('Network.loadingFinished',e=>{if(e.encodedDataLength>0){count++;bytes+=e.encodedDataLength}})
  if(mode==='limited'||mode==='routes'&&flags.has('--limited'))await cdp.send('Network.emulateNetworkConditions',{offline:false,latency:55,downloadThroughput:10e6/8,uploadThroughput:3e6/8})
  const shot=async id=>tab.screenshot({path:path.join(out,name+'-'+id+'.png'),scale:'css',animations:'disabled'})
  const wait=async()=>tab.waitForFunction(()=>!document.querySelector('.progress')&&Boolean(document.querySelector('#result')?.textContent))
  const readings=async()=>{
    await tab.waitForSelector('main .picture img[src]')
    const frame=await tab.evaluate(async()=>{
      const pictures=[...document.querySelectorAll('main .picture img')].filter(el=>el.getBoundingClientRect().top<innerHeight)
      await Promise.all(pictures.map(el=>el.decode()))
      await new Promise(res=>requestAnimationFrame(()=>requestAnimationFrame(res)))
      return {ready:Math.round(performance.now()),visible:pictures.length,rev:JSON.parse(document.querySelector('#config').textContent).rev}
    })
    await pause(150)
    const stats=await tab.evaluate(()=>{
      const nav=performance.getEntriesByType('navigation')[0]
      const rest=performance.getEntriesByType('resource')
      return {requests:1+rest.length,bytes:[nav,...rest].reduce((n,e)=>n+e.transferSize,0),fcp:Math.round(performance.getEntriesByName('first-contentful-paint')[0]?.startTime||0),warmHits:rest.filter(e=>!e.transferSize&&e.decodedBodySize).length,extra:document.documentElement.scrollWidth-innerWidth}
    })
    return {...frame,...stats}
  }
  const mark=async(action,start,c,b)=>{
    const stat=await tab.evaluate(()=>({hash:location.hash,stats:document.getElementById('result').innerText,first:[...document.querySelectorAll('main article.card')].slice(0,5).map(e=>e.dataset.key),errors:document.querySelectorAll('.error').length,extra:document.documentElement.scrollWidth-innerWidth}))
    run.steps.push({action,ms:Date.now()-start,files:count-c,bytes:bytes-b,...stat})
  }
  const query=async q=>{
    const start=Date.now(),c=count,b=bytes
    await tab.fill('#find',q)
    await tab.press('#find','Enter')
    await tab.waitForFunction(q=>(new URLSearchParams(location.hash.split('?')[1]).get('q')||'')===q,q)
    await wait()
    await mark(q||'clear',start,c,b)
  }
  const go=async(hash,name=hash)=>{
    const start=Date.now(),c=count,b=bytes
    await tab.goto(base+hash,{waitUntil:'domcontentloaded'})
    await tab.waitForFunction((value)=>document.querySelector('main')?.dataset.view===value,hash.slice(1).split('?')[0])
    await wait()
    await mark(name,start,c,b)
  }
  const click=selector=>tab.locator(selector).first().click()
  try{
    await tab.goto(base,{waitUntil:'domcontentloaded'})
    run.cold=await readings()
    if(mode==='routes'){
      for(const hash of ['#methods','#posters','#slides','#gallery?task=rag&venue=ACL&year=2026&kind=model','#gallery?year=2027']){
        const start=Date.now()
        const since=await tab.evaluate(()=>performance.now())
        await go(hash)
        await tab.waitForFunction(()=>{
          const pics=[...document.querySelectorAll('main article img')].filter(el=>el.getBoundingClientRect().top<innerHeight&&el.getBoundingClientRect().bottom>0)
          return pics.length&&pics.every(el=>el.complete&&el.naturalWidth>0)
        })
        const loaded=Date.now()-start
        await pause(300)
        const coverage=await tab.evaluate(t=>{
          const rows=performance.getEntriesByType('resource').filter(e=>e.startTime>=t&&e.transferSize>0)
          const blocks=rows.filter(e=>e.name.endsWith('.bin'))
          return {requests:rows.length,transferred:rows.reduce((n,e)=>n+e.transferSize,0),bins:blocks.length,distinctBins:new Set(blocks.map(e=>e.name)).size,binBytes:blocks.reduce((n,e)=>n+e.transferSize,0)}
        },since)
        Object.assign(run.steps.at(-1),{loaded,...coverage})
      }
      return
    }
    if(mode==='sources'){
      run.sources=[]
      for(const [id,view] of [['L49776adabc-FProject','methods'],['Ldeda9904a2-F7','gallery'],['L90156647aa-F1','gallery'],['L4045a0ddbf-F2','methods'],['Ld771fa6b78-F1','gallery'],['L88be8e8501-F18B','gallery'],['Lee60610a45-F10','gallery'],['L68daf01572-F5','methods']]){
        await go('#'+view+'?fig='+id)
        await tab.waitForSelector('dialog[open] .refs')
        await tab.waitForFunction(()=>document.querySelector('#stage img')?.naturalWidth>560)
        const src=await tab.locator('dialog .refs a').evaluateAll(rows=>rows.map(a=>[a.innerText,a.href]))
        const size=await tab.locator('#stage img').evaluate(i=>[i.naturalWidth,i.naturalHeight])
        const label=await tab.locator('dialog h2').first().innerText()
        const prompt=await tab.locator('dialog textarea').inputValue()
        const extra=await tab.locator('dialog').evaluate(i=>i.scrollWidth-i.clientWidth)
        const authors=await tab.locator('dialog .authors').first().innerText()
        const note=await tab.locator('dialog .source-note').allTextContents()
        run.sources.push({id,src,size,label,prompt,extra,authors,note})
        await shot(id)
        await click('dialog [data-op=close]')
        await tab.waitForSelector('dialog[open]',{state:'detached'})
      }
      await go('#gallery?q=Token-Aware%20Context%20Optimization')
      await tab.waitForSelector('main .credit')
      await shot('credit')
      return
    }
    if(mode==='versions'){
      run.versions=[]
      for(const [id,q] of [['Ld43229225a','RBF++ Quantifying and Optimizing Reasoning Boundaries'],['Ld43229225a','10.1109/TPAMI.2026.3708251'],['L2f600ae660','Discovery of the Hidden World with Large Language Models'],['Le7aee9b0a4','Precise Localization of Memories'],['Lf8c039d27f','Test-Time Computing for Referring Multimodal Large Language Models'],['Lf8c039d27f','10.1007/s11263-026-03100-x'],['L39b6cac86b','AnalogCoder: Analog Circuit Design via Training-Free Code Generation'],['L39b6cac86b','10.1609/aaai.v39i1.32016']]){
        await query(q)
        const item=tab.locator('main article[data-key^="'+id+'-"] .byline a').first()
        await item.click()
        await tab.waitForSelector('dialog[open] .paper .refs')
        const refs=await tab.locator('dialog[open] .paper .refs a').evaluateAll(rows=>rows.map(a=>[a.innerText,a.href]))
        run.versions.push({id,q,refs})
        await click('dialog [data-op=close]')
        await tab.waitForSelector('dialog[open]',{state:'detached'})
      }
      return
    }
    if(mode==='search'){
      await pause(350)
      for(const value of ['Xuyan Pan','Panxuyan','Yeyong Shi','Yongshi Ye','SC-Tune','Med-R2','RLVR-World'])await query(value)
      for(const value of ['MultimodalAgentBenchX','faithfulne','LCR-RAG','GraphRAG','检索增强','分布与统计','LongLLMLingua','图 2','自回归解码','NeurIPS 2026','ACL 2025 Multi-agent','10.18653/v1/2026.acl-long.1530','autoregressive decoding','自回归 解码','ACL2026热图','ACL 2026 热力图','小提琴图','KV Cache','KV缓存','LLM-as-a-judge','LCR-RAG 图 2','GraphRAG方法主图','SFT','投机解码','推理加速','智能体工具调用','智能体 工具调用','矩形树图','多智能体'])await query(value)
      return
    }
    if(mode!=='browse'){
      await tab.reload({waitUntil:'domcontentloaded'})
      run.warm=await readings()
      return
    }
    await go('#frequency?axis=venue')
    await tab.waitForSelector('.rankbox a')
    const a=tab.locator('a.rank').first()
    run.row=await a.locator('b,span').allTextContents()
    if(!mobile){
      const downloaded=tab.waitForEvent('download')
      await click('[data-op=export]')
      const csv=await downloaded
      const file=path.join(out,'venues.csv')
      await csv.saveAs(file)
      const dataset=fs.readFileSync(file,'utf8').trim().split(/\r?\n/)
      run.csv={name:csv.suggestedFilename(),rows:dataset.length-1,first:dataset[1],last:dataset.at(-1)}
    }
    await a.click()
    await tab.waitForSelector('main[data-view=gallery] .card')
    await wait()
    run.drill=await tab.locator('#result').innerText()
    await go('#gallery?task=rag&venue=ACL&year=2026&kind=model')
    await tab.waitForSelector('.card')
    await shot('multi')
    await go('#gallery')
    for(const value of ['RAG','检索增强','LCR-RAG 图 2','LCR-RAG Fig. 2','L1f404d1d82-F2','Akari Asai','Self-RAG 2024','ICML Medusa','GraphRAG'])await query(value)
    await query('LCR-RAG')
    await click('main [data-key="L1f404d1d82-F2"] .picture')
    await tab.waitForSelector('#stage img[src]')
    await tab.waitForSelector('dialog[open] details.caption')
    run.before=await tab.locator('.caption summary').innerText()
    await click('dialog [open] summary,dialog .caption summary')
    run.after=await tab.locator('.caption p').innerText()
    await click('dialog .caption summary')
    await tab.waitForFunction(()=>document.querySelector('#stage img')?.naturalWidth>750)
    await shot('closeup')
    await tab.keyboard.press('Escape')
    await tab.waitForSelector('dialog[open]',{state:'detached'})
    await go('#gallery?venue=NeurIPS&year=2026&unique=1')
    run.unique=await tab.locator('.card').evaluateAll(list=>{const ids=list.map(e=>e.dataset.key.split('-')[0]);return [ids.length,new Set(ids).size]})
    await go('#frequency?year=2026&axis=task&sort=low')
    await tab.waitForSelector('a.rank')
    run.low=(await tab.locator('a.rank b:nth-of-type(2)').allTextContents()).map(s=>Number(s.replaceAll(',','')))
    await go('#gallery?year=2027&sort=high&axis=venue')
    await tab.waitForSelector('.card')
    await shot('venues')
    await go('#slides?fig=talk-L00e58836cf-slides&slide=6')
    await tab.waitForFunction(()=>document.querySelector('#slide')?.value==='6'&&document.querySelector('#stage img')?.naturalWidth>750)
    run.slides=[]
    for(const page of [6,7]){
      await tab.waitForFunction(p=>Number(document.querySelector('#slide')?.value)===p,page)
      run.slides.push({page,source:await tab.locator('dialog .refs a').evaluateAll(a=>a.map(el=>el.getAttribute('href'))),prompt:(await tab.locator('dialog textarea').inputValue()).slice(0,350)})
      await click('dialog [data-op=compare]')
      if(page===6)await click('[data-op=page-next]')
    }
    await click('dialog [data-op=close]')
    await click('#tray [data-op=compare-open]')
    await tab.waitForFunction(()=>[...document.querySelectorAll('.compare img')].filter(el=>el.naturalWidth>750).length===2)
    run.compared=await tab.locator('.compare a').allTextContents()
    await shot('two-slides')
    await click('dialog [data-op=close]')
    await click('#tray [data-op=empty]')
  }catch(e){
    report.errors.push([name,String(e).slice(0,500)])
    await shot('failure').catch(()=>{})
  }finally{
    console.log(name,mode,n,run.cold?.ready,run.warm?.ready,run.steps.length,report.errors.length)
    await ctx.close()
    write()
  }
}
async function run(){
  const browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH||undefined,args:['--mute-audio','--disable-gpu','--disable-background-networking','--no-default-browser-check','--no-first-run','--disable-sync']})
  try{
    const modes=flags.has('--routes')?['routes']:flags.has('--queries')?['search']:flags.has('--versions')?['versions']:flags.has('--sources')?['sources']:cold?['standard','limited']:['browse']
    for(let i=0;i<(cold||1);i++)for(const mode of modes){
      for(const [name,w,h] of [['desktop',1440,920],['mobile',390,844]])await profile(browser,name,w,h,mode,i)
    }
  }finally{await browser.close()}
  if(report.errors.length){console.error(JSON.stringify(report.errors));process.exitCode=1}
}
run().catch(e=>{console.error(e);process.exitCode=1}).finally(done)

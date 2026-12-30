const fs=require('node:fs')
const path=require('node:path')
const {pathToFileURL}=require('node:url')
const {chromium}=require('playwright')
const root=path.resolve(__dirname,'..')
const label=process.argv[2]||'live'
if(!/^[A-Za-z0-9_-]+$/.test(label))throw Error(label)
const output=path.join(root,'review',label)
fs.mkdirSync(output,{recursive:true})
const staging=process.argv[3]==='stage'
const base=staging?'http://127.0.0.1:18947/':process.argv[3]==='file'?pathToFileURL(path.join(root,'dist/index.html')).href:process.argv[3]||'http://127.0.0.1:18946/'
const reduced=process.argv.includes('--brief')
const rangeFallback=process.argv.includes('--no-range')
let shutdown=()=>{}
if(staging){
  process.argv=[process.argv[0],process.argv[1],process.argv[4],'18947',...(rangeFallback?['--no-range']:[])]
  shutdown=require('./serve.cjs')
}
const report={base,stamp:new Date().toISOString(),visits:[],exceptions:[]}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
const launch=()=>chromium.launch({headless:true,executablePath:process.env.CHROME_PATH||undefined,args:['--mute-audio','--disable-gpu','--disable-background-networking','--no-default-browser-check','--no-first-run','--disable-sync']})
async function inspect(browser,name,w,h,interact){
  const mobile=w<710
  const ctx=await browser.newContext({viewport:{width:w,height:h},deviceScaleFactor:mobile?2:1,locale:'zh-CN',isMobile:mobile,hasTouch:mobile,reducedMotion:'reduce'})
  await ctx.addInitScript(()=>{
    const record=value=>{window.copied=value}
    Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async text=>record(text)}})
    document.execCommand=op=>{
      if(op!=='copy')return false
      record(document.activeElement?.value)
      return true
    }
  })
  const tab=await ctx.newPage()
  tab.setDefaultTimeout(18000)
  const log={name,w,h,actions:[],errors:[],bad:[],packs:{}}
  report.visits.push(log)
  const requests=[]
  const shot=async k=>tab.screenshot({path:path.join(output,name+'-'+k+'.png'),scale:'css',animations:'disabled'})
  const mark=async action=>{
    const result=await tab.evaluate(()=>({t:Math.round(performance.now()),hash:location.hash,items:document.querySelectorAll('main .card').length,stats:document.getElementById('result')?.textContent,heading:document.querySelector('dialog[open] h1, main h1')?.textContent,dialog:document.querySelector('dialog[open] h1')?.textContent,extra:document.documentElement.scrollWidth-innerWidth,failed:[...document.images].filter(x=>x.src&&x.complete&&!x.naturalWidth).length}))
    log.actions.push({action,...result})
  }
  tab.on('pageerror',e=>log.errors.push(String(e)))
  tab.on('response',r=>{requests.push(r.url());if(r.status()>=400)log.bad.push([r.status(),r.url()]);if(r.url().includes('.bin'))log.packs[r.status()]=(log.packs[r.status()]||0)+1})
  tab.on('console',m=>{if(m.type()==='error')log.errors.push(m.text().slice(0,200))})
  try{
    await tab.goto(base,{waitUntil:'domcontentloaded'})
    await tab.waitForSelector('.card .picture img[src]')
    await tab.evaluate(async()=>{
      const visible=[...document.querySelectorAll('.picture img')].filter(i=>i.getBoundingClientRect().top<innerHeight)
      await Promise.all(visible.map(el=>el.decode()))
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
      performance.mark('visible-ready')
    })
    await sleep(200)
    log.load=await tab.evaluate(()=>{
      const [nav]=performance.getEntriesByType('navigation')
      const res=performance.getEntriesByType('resource')
      const fp=performance.getEntriesByName('first-contentful-paint')[0]
      return {dcl:Math.round(nav.domContentLoadedEventEnd),fcp:Math.round(fp?.startTime||0),visible:Math.round(performance.getEntriesByName('visible-ready')[0].startTime),bytes:[nav,...res].reduce((a,x)=>a+x.transferSize,0),parts:res.map(e=>[e.name.split('/').pop(),e.encodedBodySize]),first:[...document.querySelectorAll('.picture img')].filter(i=>i.getBoundingClientRect().top<innerHeight).length}
    })
    log.load.requests=requests.length
    await shot('home')
    await mark('home')
    if(!interact)return
    const click=selector=>tab.locator(selector).first().click()
    const close=async()=>{await click('dialog [data-op=close]');await tab.waitForSelector('dialog[open]',{state:'detached'})}
    const nav=async view=>{
      await click('nav [data-view='+view+']')
      await tab.waitForSelector('main[data-view='+view+'] '+(view==='frequency'?'.rank':'.card'))
      await tab.waitForFunction(()=>!document.querySelector('.progress'))
      await sleep(200)
    }
    await click('main .picture')
    await tab.waitForSelector('dialog .prompt')
    await tab.waitForFunction(()=>document.querySelector('#stage img')?.naturalWidth>600)
    await mark('detail')
    await shot('detail')
    await click('dialog [data-op=plus]')
    log.zoom=await tab.locator('#percent').textContent()
    await click('dialog .prompt summary')
    log.prompt=await tab.locator('dialog textarea').inputValue()
    await click('dialog [data-op=prompt]')
    log.copied=await tab.evaluate(()=>window.copied)
    const swatch=tab.locator('dialog .color button').first()
    if(await swatch.count()){
      await swatch.click()
      log.color=[await swatch.innerText(),await tab.evaluate(()=>window.copied)]
    }
    log.source=await tab.locator('dialog .refs a').evaluateAll(elements=>elements.map(a=>a.getAttribute('href')))
    await click('dialog [data-op=paper]')
    await tab.waitForSelector('dialog .paper')
    await mark('same paper')
    await click('dialog .paper .picture')
    await tab.waitForSelector('dialog .prompt')
    await close()
    await click('main .card [data-op=compare]')
    await tab.locator('main .card [data-op=compare]').nth(1).click()
    await click('#tray [data-op=compare-open]')
    await tab.waitForSelector('.compare .stage')
    await sleep(280)
    await mark('compare')
    await shot('compare')
    await close()
    await click('#tray [data-op=empty]')
    await nav('methods')
    await mark('methods')
    await shot('methods')
    const opening=()=>tab.locator('main article.card').evaluateAll(cards=>cards.slice(0,24).map(a=>a.dataset.key))
    log.methodsStart=await opening()
    await nav('gallery')
    await mark('gallery')
    await shot('gallery')
    log.galleryStart=await opening()
    const front=tab.locator('main .card [data-op=family]').first()
    if(await front.count()){
      const id=await front.getAttribute('data-id')
      const group=tab.locator('main .card [data-op=family][data-id="'+id+'"]').first()
      const original=await group.innerText()
      await group.click()
      await tab.waitForSelector('main .sibling')
      log.openingGroup={id,original,size:await tab.locator('main .sibling').count()}
      await group.click()
      await tab.waitForSelector('main .sibling',{state:'detached'})
      log.openingGroup.collapsed=await opening()
    }
    if(!mobile){
      const units=await tab.evaluate(()=>JSON.parse(document.getElementById('config').textContent))
      const families=tab.locator('main [data-op=family]')
      if(units.stats.folded>0){
        for(let i=0;i<(units.chunks.gallery[0]>1?10:1);i++){
          await tab.evaluate(()=>window.scrollTo(0,document.body.scrollHeight))
          await sleep(210)
        }
        log.streamed=await tab.locator('main .card').count()
        await tab.goto(base+'#gallery?q=L09a78ba68d')
        await tab.waitForFunction(()=>document.querySelector('main [data-op=family]')&&!document.querySelector('.progress')&&document.querySelector('#find').value==='L09a78ba68d')
        if(await families.count()){
          const group=families.first()
          const key=await group.getAttribute('data-id')
          const held=await group.textContent()
          const btn=tab.locator('main [data-op=family][data-id="'+key+'"]').first()
          await btn.click()
          await tab.waitForSelector('main .sibling')
          await sleep(300)
          log.family={key,held,expanded:await tab.locator('main .sibling').count()}
          await shot('family')
          await btn.click()
          log.family.closed=await tab.locator('main .sibling').count()
        }
        await tab.evaluate(()=>window.scrollTo(0,0))
        if(tab.url().includes('q=')){
          await click('#clear')
          await tab.waitForFunction(()=>!location.hash.includes('q=')&&!document.querySelector('.progress'))
        }
      }
    }
    await click('[data-op=filters]')
    await tab.selectOption('#s-year','2025')
    await click('[data-op=apply]')
    await tab.waitForFunction(()=>location.hash.includes('year=2025')&&!document.querySelector('.progress'))
    await mark('year')
    await click('[data-op=filters]')
    await click('#sheet [data-op=reset]')
    await tab.waitForFunction(()=>!location.hash.includes('year='))
    await tab.fill('#find','Self-RAG')
    await tab.press('#find','Enter')
    await tab.waitForFunction(()=>location.hash.includes('Self-RAG')&&!document.querySelector('.progress'))
    await mark('query')
    await tab.fill('#find','')
    await tab.press('#find','Enter')
    await tab.waitForFunction(()=>!location.hash.includes('q=')&&!document.querySelector('.progress'))
    await nav('posters')
    await tab.waitForFunction(()=>document.querySelector('main .picture img')?.naturalWidth>0)
    await sleep(480)
    await shot('posters')
    await mark('posters')
    await click('main .picture')
    await tab.waitForSelector('dialog .prompt')
    await tab.waitForFunction(()=>document.querySelector('#stage img')?.naturalWidth>730)
    log.posterSize=await tab.locator('#stage img').evaluate(image=>[image.naturalWidth,image.naturalHeight])
    await mark('poster')
    if(staging&&!mobile){
      const original=await tab.locator('dialog .refs a').last().getAttribute('href')
      log.original=original
      if(original.includes('image.html')){
        const full=await ctx.newPage()
        await full.goto(new URL(original,base).href)
        await full.waitForFunction(()=>document.querySelector('#original')?.naturalWidth>730)
        log.originalSize=await full.locator('#original').evaluate(image=>[image.naturalWidth,image.naturalHeight])
        await full.close()
      }
    }
    await close()
    await nav('slides')
    await click('main .picture')
    await tab.waitForSelector('#slide')
    const old=Number(await tab.inputValue('#slide'))
    const dest=old===1?2:old-1
    await click(old===1?'[data-op=page-next]':'[data-op=page-back]')
    await tab.waitForFunction(n=>Number(document.querySelector('#slide')?.value)===n,dest)
    await sleep(300)
    log.slideText=(await tab.locator('dialog textarea').inputValue()).slice(0,400)
    await mark('slide')
    await shot('slide')
    await close()
    await nav('frequency')
    await click('[data-op=sort][data-id=low]')
    await tab.waitForFunction(()=>location.hash.includes('low')&&!document.querySelector('.progress'))
    await mark('low')
    await shot('frequency')
    log.low=(await tab.locator('.rankbox .rank').allTextContents()).slice(0,5)
    await click('[data-op=sort][data-id=high]')
    await tab.waitForFunction(()=>!location.hash.includes('low')&&!document.querySelector('.progress'))
    log.high=(await tab.locator('.rankbox .rank').allTextContents()).slice(0,5)
    await mark('high')
  }catch(e){
    report.exceptions.push([name,String(e).slice(0,750)])
    await shot('error').catch(()=>{})
  }finally{
    await ctx.close()
    console.log(name,JSON.stringify(log.load),log.errors.length,log.bad.length)
    fs.writeFileSync(path.join(output,'report.json'),JSON.stringify(report,null,2))
  }
}
async function run(){
 const browser=await launch()
 try{
   for(const [name,w,h] of [['desktop',1440,920],['mobile',390,844],['narrow',340,755],['tablet',820,940]].slice(0,reduced?1:4)){
     await inspect(browser,name,w,h,name==='desktop'||name==='mobile')
   }
 }finally{await browser.close()}
 console.log(JSON.stringify(report.exceptions))
 if(report.exceptions.length||report.visits.some(l=>l.errors.length||l.bad.length))process.exitCode=1
}
run().catch(e=>{console.error(e);process.exitCode=1}).finally(shutdown)

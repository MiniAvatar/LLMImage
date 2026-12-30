const http=require('node:http')
const path=require('node:path')
const fs=require('node:fs')
const os=require('node:os')
const allowed=['index.html','404.html','image.html']
const dir=fs.realpathSync(path.resolve(process.argv[2]||'dist'))
const port=Number(process.argv[3]||18946)
const lan=process.argv.includes('--lan')
const hosts=['127.0.0.1']
if(lan){
  const privateIp=/^(?:10\.|192\.168\.|172\.(?:1[6-9]|2[0-9]|3[01])\.)/
  const candidates=Object.values(os.networkInterfaces()).flat().filter(i=>i.family==='IPv4'&&!i.internal&&privateIp.test(i.address))
  const ip=candidates.find(i=>i.address.startsWith('192.168.'))||candidates[0]
  if(ip)hosts.push(ip.address)
}
if(!fs.existsSync(path.join(dir,'index.html'))||!Number.isInteger(port)||port<1024||port>65535)throw Error('Pass a built site and an unused port')
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.webp':'image/webp','.bin':'application/octet-stream','.css':'text/css; charset=utf-8'}
const servers=[]
const rangeOK=!process.argv.includes('--no-range')
const rules="default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
const metadata=path.join(dir,'_headers')
const headersText=fs.existsSync(metadata)?fs.readFileSync(metadata,'utf8'):''
const scripts=headersText.match(/script-src 'self'([^;\r\n]*)/)?.[1]||''
const hashes=scripts.match(/'sha256-[A-Za-z0-9+/]{43}='/g)||[]
const indexRules=hashes.length?rules+"; script-src 'self' "+hashes.join(' '):rules
function serve(req,res){
  const stop=status=>{
    const headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}
    if(status!==404)return res.writeHead(status,headers).end()
    fs.readFile(path.join(dir,'404.html'),(err,html)=>{
      if(err)return res.writeHead(404,headers).end()
      res.writeHead(404,{...headers,'Content-Type':types['.html'],'Content-Security-Policy':rules,'Content-Length':html.length})
      res.end(req.method==='HEAD'?undefined:html)
    })
  }
  if(req.method!=='GET'&&req.method!=='HEAD')return stop(405)
  const raw=req.url.split('?')[0]
  const key=raw==='/'?'index.html':raw.slice(1)
  if(key.includes('..')||!allowed.includes(key)&&!/^v\/[a-f0-9]{14}\/(?:[a-z]+\/)?[a-z0-9]+\.js$|^media\/(?:talks\/)?[a-f0-9]{2}\/[a-zA-Z0-9_.-]+\.webp$|^b\/[0-9a-f]{22}\.bin$/.test(key))return stop(404)
  const src=path.resolve(dir,key)
  const ext=path.extname(src)
  if(!src.startsWith(dir+path.sep)||!types[ext])return stop(404)
  const gz=ext!=='.webp'&&ext!=='.bin'&&/\bgzip\b/.test(req.headers['accept-encoding']||'')&&fs.existsSync(src)&&fs.existsSync(src+'.gz')
  const file=gz?src+'.gz':src
  fs.stat(file,(err,st)=>{
    if(err||!st.isFile())return stop(404)
    const etag='"'+st.size.toString(16)+'-'+Math.round(st.mtimeMs).toString(16)+'"'
    const headers={'Content-Type':types[ext],'Content-Length':st.size,'Cache-Control':ext==='.html'?'no-cache':'public,max-age=31536000,immutable','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff','ETag':etag}
    if(ext!=='.webp')headers.Vary='Accept-Encoding'
    if(ext==='.html')headers['Content-Security-Policy']=key==='index.html'?indexRules:rules
    if(gz)headers['Content-Encoding']='gzip'
    if(req.headers['if-none-match']===etag)return res.writeHead(304,headers).end()
    let range
    if(ext==='.bin'&&rangeOK){
      headers['Accept-Ranges']='bytes'
      const match=/^bytes=(\d+)-(\d*)$/.exec(req.headers.range||'')
      if(match){
        const start=Number(match[1]),end=match[2]?Math.min(st.size-1,Number(match[2])):st.size-1
        if(start>end||start>=st.size)return res.writeHead(416,{'Content-Range':'bytes */'+st.size}).end()
        headers['Content-Length']=end-start+1
        headers['Content-Range']='bytes '+start+'-'+end+'/'+st.size
        range={start,end}
      }
    }
    const status=range?206:200
    if(req.method==='HEAD')return res.writeHead(status,headers).end()
    const stream=fs.createReadStream(file,range)
    stream.on('open',()=>{res.writeHead(status,headers);stream.pipe(res)})
    stream.on('error',()=>res.headersSent?res.destroy():stop(503))
    res.on('close',()=>stream.destroy())
  })
}
for(const host of hosts){
  const server=http.createServer(serve)
  servers.push(server)
  server.on('error',err=>{
    console.error(host,err.message)
    if(host==='127.0.0.1')process.exit(1)
  })
  server.listen(port,host,()=>console.log(process.pid,'http://'+host+':'+port+'/',dir))
}
module.exports=()=>{for(const server of servers){server.close();server.closeAllConnections()}}

/* Browser -> handover -> real importer -> rebuilt-page star acknowledgement. */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const http=require('node:http');
const os=require('node:os');
const path=require('node:path');
const {spawnSync}=require('node:child_process');
const {chromium}=require('playwright');
async function main(){
 const root=path.resolve(process.argv[2]||__dirname), repo=path.basename(root);
 const kind=repo==='map_of_the_day'?'map-of-the-day':'postcard-of-the-day';
 const id=repo==='map_of_the_day'?'2021668628':'star-sync-fixture', token='github_pat_fixture_credentials_only';
 const temp=fs.mkdtempSync(path.join(os.tmpdir(),'star-sync-'));
 for(const name of ['apply_decisions.py','review_caption_edits.py'])fs.copyFileSync(path.join(root,name),path.join(temp,name));
 fs.writeFileSync(path.join(temp,'pool.json'),JSON.stringify({entries:[{id,t:'Picturesque Map of Havana with House Numbers.'}]}));
 fs.writeFileSync(path.join(temp,'curation.json'),JSON.stringify({starred:[id],vetoed:[],untranslate:[],reviewed_to:'2099-12-31'}));
 const current=()=>JSON.parse(fs.readFileSync(path.join(temp,'curation.json')));
 const apply=block=>spawnSync('python3',['apply_decisions.py'],{cwd:temp,input:JSON.stringify(block),encoding:'utf8'});
 const server=http.createServer((req,res)=>{
  const name=new URL(req.url,'http://localhost').pathname.endsWith('curate.html')?'curate.html':'index.html';
  let html=fs.readFileSync(path.join(root,'docs',name),'utf8');
  html=html.replace(/(<script id="data" type="application\/json">)([\s\S]*?)(<\/script>)/,(_,start,payload,end)=>{
   const d=JSON.parse(payload), c=current();
   d.starred=c.starred;d.vetoed=[];d.flagged=[];d.reviewed_to='2099-12-31';d.star_revisions=c.star_revisions||{};
   d.caption_sources={[id]:{was:'Picturesque Map of Havana with House Numbers.',previous:null,year:'1853'}};
   d.caption_corrections={};d.anyold=false;
   d.items=[{...d.items[0],id,t:'Picturesque Map of Havana with House Numbers.',title:'Picturesque Map of Havana with House Numbers.',img:'',thumb:'',new:true,fx:false,sx:false}];
   d.cells=[{cell:'fixture',label:'Fixture',ids:[id],need:1,starred:0,depth:1}];d.star_min=1;
   return start+JSON.stringify(d).replace(/</g,'\\u003c')+end;
  });
  res.setHeader('content-type','text/html');res.end(html);
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 let browser;
 try{
  browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_EXECUTABLE_PATH||(fs.existsSync('/usr/bin/chromium')?'/usr/bin/chromium':undefined)});
  const context=await browser.newContext(), comments=[], posts=[], errors=[];
  context.on('page',page=>page.on('pageerror',error=>errors.push(error.message)));
  await context.addInitScript(()=>{const timeout=window.setTimeout.bind(window);window.setTimeout=(fn,ms,...args)=>timeout(fn,ms===10000?30:ms,...args);});
  await context.route('**/*',async route=>{
   const request=route.request(), url=new URL(request.url());
   if(url.hostname==='127.0.0.1')return route.continue();
   if(url.hostname!=='api.github.com')return route.abort();
   const headers={'access-control-allow-origin':'*','access-control-allow-headers':'authorization,content-type,x-github-api-version','access-control-allow-methods':'GET,POST,OPTIONS'};
   if(request.method()==='OPTIONS')return route.fulfill({status:204,headers});
   let value;
   if(url.pathname==='/user')value={login:'nikokoren'};
   else if(request.method()==='POST'){
    const body=request.postDataJSON().body, block=JSON.parse(/```queue\n([\s\S]*?)\n```/.exec(body)[1]);
    const result=apply(block);assert.equal(result.status,0,result.stderr);posts.push(block);
    value={id:1000+posts.length,body,user:{login:'nikokoren'},created_at:'2026-12-04T22:00:00Z'};
    comments.push(value,{user:{login:'github-actions[bot]'},body:'<!-- daily-review-receipt '+JSON.stringify({comment_id:value.id,state:'applied',run_url:`https://github.com/nikokoren/${repo}/actions/runs/99`})+' -->'});
   }else value=comments;
   return route.fulfill({status:request.method()==='POST'?201:200,headers,contentType:'application/json',body:JSON.stringify(value)});
  });
  const origin=`http://127.0.0.1:${server.address().port}`, first=await context.newPage();
  await first.goto(origin+'/docs/index.html');
  await first.evaluate(({kind,id})=>{
   localStorage.setItem('queue:'+kind,JSON.stringify({star:[id]}));
   localStorage.setItem('queue:'+kind+':old-window',JSON.stringify({star:[id]}));
  },{kind,id});
  await first.reload();
  const second=await context.newPage();await second.goto(origin+'/docs/curate.html');
  assert.equal(await first.locator('.star').textContent(),'Unstar');
  await first.locator('.star').click();
  await second.waitForFunction(()=>document.querySelector('.card').dataset.star==='0');
  await first.reload();assert.equal(await first.locator('.card').getAttribute('data-star'),'0');
  await first.locator('#hand').click();await first.locator('#github-token').fill(token);await first.locator('#github-remember').check();
  await first.getByRole('button',{name:'Connect and submit',exact:true}).click();
  await first.waitForFunction(()=>document.getElementById('handover-status').textContent.startsWith('Saved.'));
  assert.deepEqual(posts[0].star_changes,[{id,starred:false,previous:0}]);assert.deepEqual(current().starred,[]);
  const old=posts[0];await first.reload();
  assert.equal(await first.locator('.card').getAttribute('data-star'),'0');
  await first.locator('#hand').click();await first.waitForFunction(()=>document.getElementById('handover-status').textContent.includes('No new decisions'));
  assert.equal(posts.length,1);
  await second.reload();assert.equal(await second.locator('.card').getAttribute('data-star'),'0');
  await second.locator('.star').click();await second.locator('#hand').click();
  await second.waitForFunction(()=>document.getElementById('handover-status').textContent.startsWith('Saved.'));
  assert.deepEqual(posts[1].star_changes,[{id,starred:true,previous:1}]);assert.deepEqual(current().starred,[id]);
  await first.reload();assert.equal(await first.locator('.card').getAttribute('data-star'),'1');
  const stale=apply(old);assert.notEqual(stale.status,0);assert.deepEqual(current().starred,[id]);
  await first.evaluate(({kind,id})=>localStorage.setItem('daily-review:stars:'+kind,JSON.stringify({[id]:{id,starred:false,previous:0}})),{kind,id});
  await first.reload();assert.equal(await first.locator('.card').getAttribute('data-star'),'1');
  assert.match(await first.locator('#star-sync-status').textContent(),/superseded/);
  assert.deepEqual(errors,[]);
  console.log(repo,'unstar, cross-tab sync, reload, real import, legacy snapshot protection, restar and stale replay passed');
  await context.close();
 }finally{if(browser)await browser.close();await new Promise(resolve=>server.close(resolve));fs.rmSync(temp,{recursive:true,force:true});}
}
main().catch(error=>{console.error(error);process.exitCode=1;});

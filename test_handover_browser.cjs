const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');
const TOKEN='github_pat_fixture_credentials_only';
async function main(){
 const root=path.resolve(process.argv[2]||__dirname);
 const repo=path.basename(root), kind=repo==='map_of_the_day'?'map-of-the-day':'postcard-of-the-day';
 let published=[];
 const server=http.createServer((req,res)=>{
  const file=path.resolve(root,'.'+new URL(req.url,'http://localhost').pathname);
  if(!file.startsWith(root+path.sep)){res.writeHead(403);res.end();return;}
  fs.readFile(file,(error,data)=>{
   if(error){res.writeHead(404);res.end();return;}
   if(file.endsWith('.html') && new URL(req.url,'http://localhost').searchParams.has('published')){
    data=data.toString().replace(/(<script id="data" type="application\/json">)([\s\S]*?)(<\/script>)/,(_,start,payload,end)=>{
     const snapshot=JSON.parse(payload);
     for(const edit of published){
      snapshot.caption_corrections[edit.id]={was:edit.was,title:edit.title};
      if(snapshot.caption_sources[edit.id])snapshot.caption_sources[edit.id].previous={was:edit.was,title:edit.title,note:'Saved owner caption'};
     }
     return start+JSON.stringify(snapshot).replace(/</g,'\\u003c')+end;
    });
   }
   res.setHeader('content-type',file.endsWith('.html')?'text/html':'application/json');res.end(data);
  });
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 let browser;
 try {
  browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_EXECUTABLE_PATH || (fs.existsSync('/usr/bin/chromium')?'/usr/bin/chromium':undefined)});
  const context=await browser.newContext();
  await context.addInitScript(()=>{
   const timeout=window.setTimeout.bind(window);
   window.setTimeout=(fn,ms,...args)=>timeout(fn,ms===10000?30:ms,...args);
  });
  const page=await context.newPage(), errors=[], comments=[], posts=[];let login='nikokoren', failPost=false;
  page.on('pageerror',error=>errors.push(error.message));
  await context.route('**/*',async route=>{
   const request=route.request(), url=new URL(request.url());
   if(url.hostname==='127.0.0.1')return route.continue();
   if(url.hostname!=='api.github.com')return route.abort();
   const headers={'access-control-allow-origin':'*','access-control-allow-headers':'authorization,content-type,x-github-api-version','access-control-allow-methods':'GET,POST,OPTIONS'};
   if(request.method()==='OPTIONS')return route.fulfill({status:204,headers});
   assert.equal(request.headers().authorization,'Bearer '+TOKEN);
   assert.ok(!request.url().includes(TOKEN));
   let data;
   if(url.pathname==='/user')data={login};
   else {
    assert.equal(url.pathname,`/repos/nikokoren/${repo}/issues/1/comments`);
    if(request.method()==='POST'){
     assert.ok(!request.postData().includes(TOKEN));
     if(failPost)return route.fulfill({status:503,headers,contentType:'application/json',body:'{}'});
     const body=request.postDataJSON().body, id=1000+posts.length;
     const match=/```queue\s*\n([\s\S]*?)\n```/.exec(body);assert.ok(match);
     const block=JSON.parse(match[1]);assert.equal(block.queue,kind);posts.push(block);
     const comment={id,body,user:{login:'nikokoren'},created_at:'2026-12-02T18:00:00Z'};
     comments.push(comment,{id:id+500,user:{login:'github-actions[bot]'},body:'<!-- daily-review-receipt '+JSON.stringify({comment_id:id,state:'applied',run_url:`https://github.com/nikokoren/${repo}/actions/runs/99`})+' -->'});
     data=comment;
    } else data=comments;
   }
   return route.fulfill({status:request.method()==='POST'?201:200,headers,contentType:'application/json',body:JSON.stringify(data)});
  });
  const origin=`http://127.0.0.1:${server.address().port}`;
  for(const name of ['index.html','curate.html']){
   await page.goto(origin+'/docs/'+name);
   // A previous rewrite is still editable; all cards in both views can be edited.
   const fixed=page.locator('.card[data-fix="live"] .caption-edit');
   const editButton=name==='index.html' && await fixed.count() ? fixed.first() : page.locator('.caption-edit').first();
   await editButton.click();
   assert.ok(await page.locator('#caption-source').textContent());
   assert.ok(await page.locator('#caption-date').textContent());
   const title='Owner caption from '+name;
   await page.locator('#caption-text').fill('x'.repeat(121));
   await page.getByRole('button',{name:'Save caption edit',exact:true}).click();
   assert.ok(await page.locator('#caption-dialog').isVisible(),'overlong caption was saved');
   await page.locator('#caption-text').fill(title);
   assert.equal(await page.locator('#caption-preview').textContent(),title);
   if(process.env.CAPTION_SCREENSHOTS)await page.screenshot({path:path.join(process.env.CAPTION_SCREENSHOTS,repo+'-'+name+'.png')});
   await page.getByRole('button',{name:'Save caption edit',exact:true}).click();
   const drafts=await page.evaluate(kind=>JSON.parse(localStorage.getItem('daily-review:caption-edits:'+kind)),kind);
   const edit=Object.values(drafts).find(value=>value.title===title);assert.ok(edit);
   if(name==='index.html' && await fixed.count())assert.ok(edit.previous,'editing did not retain previous rewrite version');
   await page.reload();
   assert.equal(await page.locator('.card').filter({has:page.locator('.t',{hasText:title})}).first().locator('.t').textContent(),title);
   // Cancel leaves the saved draft alone. Discard restores the published text.
   const draftCard=page.locator('.card[data-caption-id='+JSON.stringify(edit.id)+']').first();
   await draftCard.locator('.caption-edit').click();
   await page.locator('#caption-text').fill('Cancelled edit');await page.locator('#caption-cancel').click();
   assert.equal(await draftCard.locator('.t').textContent(),title);
   await draftCard.locator('.caption-edit').click();await page.locator('#caption-discard').click();
   assert.notEqual(await draftCard.locator('.t').textContent(),title);
   await draftCard.locator('.caption-edit').click();await page.locator('#caption-text').fill(title);
   await page.locator('#caption-save').click();

   await page.locator('.card[data-veto="0"] .veto').first().click();
   assert.ok((await page.locator('#handover-status').textContent()).includes('Decisions changed'));
   const decisionCount=await page.evaluate(kind=>JSON.parse(localStorage.getItem('queue:'+kind)).veto.length,kind);
   await page.getByRole('button',{name:'Hand over decisions',exact:true}).click();
   if(name==='index.html'){
    await page.locator('#github-dialog').waitFor({state:'visible'});
    await page.locator('#github-token').fill(TOKEN);await page.locator('#github-remember').check();
    await page.getByRole('button',{name:'Connect and submit',exact:true}).click();
   }
   await page.waitForFunction(()=>document.getElementById('handover-status').textContent.startsWith('Saved.'));
   assert.ok(await page.evaluate(({kind,count})=>JSON.parse(localStorage.getItem('queue:'+kind)).veto.length===count,{kind,count:decisionCount}));
   assert.equal(await page.locator('#github-token').inputValue(),'');
   assert.ok(posts.at(-1).captions.some(value=>value.title===title),'caption edit missing from GitHub handover');
   assert.ok(posts.at(-1).captions.every(value=>typeof value.was==='string' && Object.hasOwn(value,'previous')));
   const submitted=posts.length;
   await page.getByRole('button',{name:'Hand over decisions',exact:true}).click();
   await page.waitForTimeout(100);
   assert.equal(posts.length,submitted,'duplicate handover created a new comment');
   if(name==='index.html')assert.ok(posts.at(-1).reviewed_to);
   else assert.equal(posts.at(-1).reviewed_to,undefined,'curation advanced the dated review window');
   console.log(repo,name,'caption editing, reload, cancel/discard, handover, confirmed save and duplicate protection passed');
  }
  // Once a rebuilt page includes the manual caption, its retained local draft
  // no longer submits again. A further edit uses the newly published version.
  published=posts.at(-1).captions;
  await page.goto(origin+'/docs/curate.html?published=1');
  await page.getByRole('button',{name:'Export',exact:true}).click();
  const refreshed=JSON.parse(/```queue\n([\s\S]*?)\n```/.exec(await page.locator('#out').inputValue())[1]);
  assert.deepEqual(refreshed.captions,[]);await page.locator('#close').click();
  const savedEdit=published.find(edit=>edit.title==='Owner caption from curate.html');
  const savedCard=page.locator('.card[data-caption-id='+JSON.stringify(savedEdit.id)+']').first();
  assert.equal(await savedCard.locator('.t').textContent(),savedEdit.title);
  assert.equal(await savedCard.locator('.caption-draft').isVisible(),false);
  await savedCard.locator('.caption-edit').click();
  await page.locator('#caption-text').fill('Edited again after publication');await page.locator('#caption-save').click();
  const revised=await page.evaluate(({kind,id})=>JSON.parse(localStorage.getItem('daily-review:caption-edits:'+kind))[id],{kind,id:savedEdit.id});
  assert.equal(revised.previous.title,savedEdit.title);
  // Failed requests must leave the local review and a recoverable journal.
  await page.locator('.card[data-veto="0"] .veto').first().click();failPost=true;
  const before=await page.evaluate(kind=>localStorage.getItem('queue:'+kind),kind);
  await page.getByRole('button',{name:'Hand over decisions',exact:true}).click();
  await page.waitForFunction(()=>document.getElementById('handover-status').textContent.includes('kept'));
  assert.equal(await page.evaluate(kind=>localStorage.getItem('queue:'+kind),kind),before);
  failPost=false;
  await page.getByRole('button',{name:'Retry submission',exact:true}).click();
  await page.waitForFunction(()=>document.getElementById('handover-status').textContent.startsWith('Saved.'));
  await page.getByRole('button',{name:'GitHub connected',exact:true}).click();
  await page.getByRole('button',{name:'Disconnect',exact:true}).click();
  assert.equal(await page.evaluate(()=>localStorage.getItem('daily-review:github-connection:v1')),null);
  await page.getByRole('button',{name:'Export',exact:true}).click();assert.ok((await page.locator('#out').inputValue()).startsWith('```queue\n'));
  assert.ok(JSON.parse(/```queue\n([\s\S]*?)\n```/.exec(await page.locator('#out').inputValue())[1]).captions.length);
  await page.evaluate(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:async()=>{throw new Error('denied');}},configurable:true}));
  await page.getByRole('button',{name:'Copy',exact:true}).click();
  assert.ok((await page.locator('#copied').textContent()).includes('Ctrl+C'));
  await page.locator('#close').click();
  await page.setViewportSize({width:390,height:844});
  await page.emulateMedia({colorScheme:'dark'});
  await page.locator('.caption-edit').first().click();
  const bounds=await page.locator('#caption-dialog').boundingBox();
  assert.ok(bounds.x>=0 && bounds.x+bounds.width<=390,'mobile editor overflows the screen');
  await page.locator('#caption-text').fill('A clear caption on a small screen');
  await page.locator('#caption-save').scrollIntoViewIfNeeded();
  assert.ok(await page.locator('#caption-save').isVisible());
  if(process.env.CAPTION_SCREENSHOTS)await page.screenshot({path:path.join(process.env.CAPTION_SCREENSHOTS,repo+'-mobile-editor.png')});
  await page.locator('#caption-cancel').click();
  assert.deepEqual(errors,[]);
  console.log(repo,'failed submission preserves review; disconnect and export fallback passed');
  await context.close();
 } finally {if(browser)await browser.close();await new Promise(resolve=>server.close(resolve));}
}
main().catch(error=>{console.error(error);process.exitCode=1;});

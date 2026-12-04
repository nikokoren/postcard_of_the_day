const {test} = require('node:test');
const assert = require('node:assert/strict');
const {webcrypto} = require('node:crypto');
const {Client,pendingBlock} = require('./review_handover.js');
const TOKEN='github_pat_fixture_credentials_only';
function storage() {const data=new Map();return {getItem:k=>data.get(k)||null,setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k),data};}
function response(data,status=200,headers={}) {return {ok:status<300,status,json:async()=>data,
 headers:{get:name=>{const key=Object.keys(headers).find(k=>k.toLowerCase()===name.toLowerCase());return key===undefined?null:String(headers[key]);}}};}
function fixture(kind='map-of-the-day') {
 const store=storage(), session=storage(), calls=[], comments=[];let postError=0,errorBody={},errorHeaders={},lost=false,login='nikokoren';
 const api=async(url,options)=>{
  calls.push({url,options});
  if(url.endsWith('/user'))return response({login});
  if(options.method==='POST'){
   if(postError)return response(errorBody,postError,errorHeaders);
   const comment={id:123,user:{login:'nikokoren'},body:JSON.parse(options.body).body};comments.push(comment);
   if(lost){lost=false;throw new Error('network with '+TOKEN);}
   return response(comment,201);
  }
  return response(comments);
 };
 const client=new Client(kind,{storage:store,sessionStorage:session,fetch:api,crypto:webcrypto,clock:()=>new Date('2026-12-02T18:00:00Z')});
 return {client,store,session,calls,comments,setError:(n,body={},headers={})=>{postError=n;errorBody=body;errorHeaders=headers;},setLost:()=>lost=true,setLogin:l=>login=l,posts:()=>calls.filter(c=>c.options.method==='POST')};
}
const block=()=>({queue:'map-of-the-day',from:'2026-12-05',to:'2026-12-18',reviewed_to:'2026-12-18',vetoed:['old','new-veto'],starred:['old-star','new-star','new-veto'],untranslate:[{id:'flag',source:'Text',shown:'Words'}]});
const baseline=()=>({vetoed:['old'],starred:['old-star'],flagged:[],reviewed_to:'2026-12-17'});

test('only pending deltas are submitted, and curate never advances the dated window',()=>{
 const delta=pendingBlock(block(),baseline());assert.deepEqual(delta.starred,['new-star']);assert.deepEqual(delta.vetoed,['new-veto']);assert.equal(delta.untranslate.length,1);
 const curate=pendingBlock({queue:'postcard-of-the-day',vetoed:['one'],starred:[]},{});assert.equal(curate.reviewed_to,undefined);assert.equal(curate.to,undefined);
 assert.equal(pendingBlock({queue:'map-of-the-day',reviewed_to:'2026-12-17'},baseline()),null);
});
test('owner auth is checked and remembering is explicit',async()=>{
 const f=fixture();f.setLogin('another-person');await assert.rejects(f.client.connect(TOKEN,true),/owner/);assert.equal(f.client.token,'');assert.equal(f.store.data.size,0);
 f.setLogin('nikokoren');await f.client.connect(TOKEN,false);assert.equal(f.store.data.size,0);
 await f.client.connect(TOKEN,true);assert.ok([...f.store.data.values()].some(v=>v.includes(TOKEN)));
 f.client.disconnect();assert.equal(f.client.token,'');assert.equal(f.store.data.size,0);
});
test('submission uses only GitHub API headers and records queued rather than saved',async()=>{
 const f=fixture();await f.client.connect(TOKEN,false);const record=await f.client.submit(block(),baseline());assert.equal(record.phase,'queued');assert.equal(record.commentId,123);
 const call=f.posts()[0];assert.equal(call.url,'https://api.github.com/repos/nikokoren/map_of_the_day/issues/1/comments');assert.equal(call.options.headers.Authorization,'Bearer '+TOKEN);assert.equal(call.options.credentials,'omit');assert.equal(call.options.redirect,'error');assert.equal(call.options.referrerPolicy,'no-referrer');
 assert.ok(!call.options.body.includes(TOKEN));assert.ok(!JSON.stringify([...f.store.data]).includes(TOKEN));assert.ok(call.options.body.includes('new-star'));assert.ok(!call.options.body.includes('old-star'));
});
test('same pending handoff does not create duplicate comments',async()=>{
 const f=fixture();await f.client.connect(TOKEN,false);await f.client.submit(block(),baseline());await f.client.submit(block(),baseline());assert.equal(f.posts().length,1);
});
test('double clicks cannot race two writes',async()=>{
 const f=fixture();await f.client.connect(TOKEN,false);const first=f.client.submit(block(),baseline());await assert.rejects(f.client.submit(block(),baseline()),/already in progress/);await first;assert.equal(f.posts().length,1);
});
test('a lost POST response is recovered from the original marker',async()=>{
 const f=fixture();await f.client.connect(TOKEN,false);f.setLost();await assert.rejects(f.client.submit(block(),baseline()),error=>!error.message.includes(TOKEN));assert.equal(f.client.latest().phase,'uncertain');
 const record=await f.client.submit(block(),baseline());assert.equal(record.phase,'queued');assert.equal(record.commentId,123);assert.equal(f.posts().length,1);
});
test('only a matching Actions receipt can confirm a save',async()=>{
 const f=fixture();await f.client.connect(TOKEN,false);let record=await f.client.submit(block(),baseline());
 function receipt(user,id,state='applied'){return {user:{login:user},body:'<!-- daily-review-receipt '+JSON.stringify({comment_id:id,state,run_url:'https://github.com/nikokoren/map_of_the_day/actions/runs/99'})+' -->'};}
 f.comments.push(receipt('stranger',123),receipt('nikokoren',123),receipt('github-actions[bot]',124));record=await f.client.status(record);assert.equal(record.phase,'queued');
 f.comments.push(receipt('github-actions[bot]',123));record=await f.client.status(record);assert.equal(record.phase,'applied');assert.ok(record.runUrl.endsWith('/99'));
 await f.client.submit(block(),baseline());assert.equal(f.posts().length,1);
});
test('failure retains the journal and permits a deliberate retry',async()=>{
 const f=fixture();await f.client.connect(TOKEN,false);let record=await f.client.submit(block(),baseline());f.comments.push({user:{login:'github-actions[bot]'},body:'<!-- daily-review-receipt {"comment_id":123,"state":"failed","run_url":"https://malicious.invalid/"} -->'});
 record=await f.client.status(record);assert.equal(record.phase,'failed');assert.equal(record.runUrl,undefined);await f.client.submit(block(),baseline());assert.equal(f.posts().length,2);
});
test('explicit API refusals allow retry without claiming an ambiguous write',async()=>{
 const f=fixture();await f.client.connect(TOKEN,false);f.setError(403);await assert.rejects(f.client.submit(block(),baseline()),/Issues read\/write/);assert.equal(f.client.latest().phase,'rejected');f.setError(0);assert.equal((await f.client.submit(block(),baseline())).phase,'queued');
});
test('expired auth is cleared without clearing decisions or submission history',async()=>{
 const f=fixture();await f.client.connect(TOKEN,true);f.setError(401);await assert.rejects(f.client.submit(block(),baseline()),/expired/);assert.equal(f.client.token,'');assert.equal(f.client.latest().phase,'rejected');assert.ok([...f.store.data.keys()].some(k=>k.includes('submissions')));assert.ok(![...f.store.data.values()].some(v=>v.includes(TOKEN)));
});
test('no POST occurs if the journal cannot be persisted',async()=>{
 const f=fixture();await f.client.connect(TOKEN,false);f.store.setItem=()=>{throw new Error('quota')};await assert.rejects(f.client.submit(block(),baseline()),/storage/);assert.equal(f.posts().length,0);
});
test('the correct repository is selected for postcards and unknown queues are refused',async()=>{
 const f=fixture('postcard-of-the-day');await f.client.connect(TOKEN,false);await f.client.submit({queue:'postcard-of-the-day',vetoed:['one']},{});assert.ok(f.posts()[0].url.includes('/postcard_of_the_day/issues/1/comments'));assert.throws(()=>new Client('unknown'),/not configured/);
});

test('an unconfirmed request can be deliberately retried after checking for its marker',async()=>{
 const f=fixture();await f.client.connect(TOKEN,false);
 const original=f.client.fetch;let fail=true;
 f.client.fetch=async(url,options)=>{if(options.method==='POST'&&fail){fail=false;throw new Error('offline');}return original(url,options);};
 await assert.rejects(f.client.submit(block(),baseline()));assert.equal(f.client.latest().phase,'uncertain');
 const marker=f.client.latest().marker;
 const record=await f.client.submit(block(),baseline(),{retryUnconfirmed:true});assert.equal(record.phase,'queued');assert.equal(record.marker,marker);assert.equal(f.comments.length,1);
});

test('corrupt submission journals cannot break the page or supply links',async()=>{
 const f=fixture();f.store.setItem(f.client.key,JSON.stringify({bad:{started:null,runUrl:'javascript:bad()'}}));assert.equal(f.client.latest(),null);
 await f.client.connect(TOKEN,false);assert.equal((await f.client.submit(block(),baseline())).phase,'queued');
});

test('default connection survives same-tab navigation without remembering on the device',async()=>{
 const f=fixture();await f.client.connect(TOKEN,false);assert.equal(f.store.data.size,0);
 const next=new Client('postcard-of-the-day',{storage:f.store,sessionStorage:f.session,fetch:f.client.fetch,crypto:webcrypto});
 assert.equal(next.token,TOKEN);assert.equal(next.verified,false);next.disconnect();assert.equal(f.session.data.size,0);
});

test('token permission refusals explain selected repositories and the separate Issues permission',async()=>{
 const f=fixture();await f.client.connect(TOKEN,false);
 f.setError(403,{message:'Resource not accessible by personal access token'},{'X-GitHub-Request-Id':'ABCD:1234'});
 await assert.rejects(f.client.submit(block(),baseline()),error=>error.code==='permissions'&&error.message.includes('Only select repositories')&&error.message.includes('Metadata')&&error.message.includes('Issues read/write')&&error.message.includes('ABCD:1234'));
 assert.equal(f.client.latest().phase,'rejected');assert.equal(f.client.token,TOKEN);
});
test('primary and secondary limits are not reported as missing write permissions',async()=>{
 for(const [status,body,headers] of [[403,{message:'API rate limit exceeded'},{'X-RateLimit-Remaining':'0'}],[403,{message:'You have exceeded a secondary rate limit'},{}],[429,{}, {'Retry-After':'60'}]]){
  const f=fixture();await f.client.connect(TOKEN,false);f.setError(status,body,headers);
  await assert.rejects(f.client.submit(block(),baseline()),error=>error.code==='rate_limit'&&!error.message.includes('Issues read/write'));
  assert.equal(f.client.latest().phase,'rejected');
 }
});
test('locked issues are distinguished from token permissions',async()=>{
 const f=fixture();await f.client.connect(TOKEN,false);f.setError(403,{message:'This issue is locked'});
 await assert.rejects(f.client.submit(block(),baseline()),error=>error.code==='locked'&&error.message.includes('Unlock'));
});
test('unclassified GitHub reasons are rendered without credential values',async()=>{
 const f=fixture();await f.client.connect(TOKEN,false);f.setError(403,{message:'Denied credential '+TOKEN+' and ghp_otherfixturecredential'});
 await assert.rejects(f.client.submit(block(),baseline()),error=>error.code==='forbidden'&&error.message.includes('credential redacted')&&!error.message.includes(TOKEN)&&!error.message.includes('ghp_otherfixturecredential'));
});

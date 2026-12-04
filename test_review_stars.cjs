const {test} = require('node:test');
const assert = require('node:assert/strict');
const {create} = require('./review_stars.js');
function storage(){const map=new Map();return {getItem:k=>map.get(k)||null,setItem:(k,v)=>map.set(k,v)};}
const data=(starred=[],star_revisions={})=>({kind:'map-of-the-day',starred,star_revisions});

test('unstarring a published star survives reload and is an explicit decision',()=>{
 const saved=storage(), stars=new Set(['havana']), sync=create(data(['havana']),stars,saved);
 sync.record('havana',false);assert.equal(stars.has('havana'),false);
 assert.deepEqual(sync.changes(),[{id:'havana',starred:false,previous:0}]);
 const reloaded=new Set(['havana']);create(data(['havana']),reloaded,saved);
 assert.equal(reloaded.has('havana'),false);
});
test('published removals outrank old full-star snapshots and acknowledge the local change',()=>{
 const saved=storage();create(data(['havana']),new Set(['havana']),saved).record('havana',false);
 const stars=new Set(['havana','new-unsaved']);
 const sync=create(data([],{havana:1}),stars,saved);
 assert.equal(stars.has('havana'),false);assert.equal(stars.has('new-unsaved'),true);
 assert.deepEqual(sync.changes(),[]);assert.equal(sync.message(),'');
});
test('a later intentional restar uses the latest saved revision',()=>{
 const saved=storage(), stars=new Set();const sync=create(data([],{havana:1}),stars,saved);
 sync.record('havana',true);assert.ok(stars.has('havana'));
 assert.deepEqual(sync.changes(),[{id:'havana',starred:true,previous:1}]);
 const published=create(data(['havana'],{havana:2}),new Set(),saved);
 assert.deepEqual(published.changes(),[]);
});
test('stale opposite drafts cannot overrule newer saved decisions',()=>{
 const saved=storage();create(data(['havana']),new Set(['havana']),saved).record('havana',false);
 const stars=new Set(),sync=create(data(['havana'],{havana:2}),stars,saved);
 assert.ok(stars.has('havana'));assert.deepEqual(sync.changes(),[]);
 assert.match(sync.message(),/superseded/);
 sync.record('havana',false);assert.deepEqual(sync.changes(),[{id:'havana',starred:false,previous:2}]);
});
test('two pages share removals without discarding unrelated drafts',()=>{
 const saved=storage(),a=new Set(['havana']),b=new Set(['havana']);
 const first=create(data(['havana']),a,saved), second=create(data(['havana']),b,saved);
 first.record('havana',false);second.refresh();assert.equal(b.has('havana'),false);
 second.record('other',true);first.refresh();assert.ok(a.has('other'));
 assert.equal(first.changes().length,2);
});
test('turning off a pending legacy star remains off even when old window keys return it',()=>{
 const saved=storage(),sync=create(data(),new Set(['havana']),saved);
 sync.record('havana',false);
 const replay=new Set(['havana']);const reloaded=create(data(),replay,saved);
 assert.equal(replay.has('havana'),false);assert.equal(reloaded.changes()[0].starred,false);
});
test('an older open page respects newer edits made on another page',()=>{
 const saved=storage(),oldStars=new Set(['havana']);
 const old=create(data(['havana']),oldStars,saved);
 const newer=create(data([],{havana:1}),new Set(),saved);
 newer.record('havana',true);old.refresh();old.record('havana',false);
 assert.deepEqual(old.changes(),[{id:'havana',starred:false,previous:1}]);
});

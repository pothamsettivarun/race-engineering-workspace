'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {distribution,label}=require('../web/damper.js');
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-10,[a,b].join(' vs '));
function calculate(values,opts={},bounds=[0,100],time=null){
  const sample=values.map((_,i)=>i);
  return distribution({sample,elapsed:sample,distance:sample,rate:1,breaks:[],
    channels:{v:{values}},...opts},'v',10,bounds,time);
}

test('exact interior edges go right and explicit tails reconcile',()=>{
  for(const [v,id] of [[-101,0],[-100,1],[-10,10],[-.1,10],[0,11],[10,12],[99.9,20],[100,21]]){
    const r=calculate([v-5,v+5]);
    close(r.bins[id].seconds,1);
    close(r.bins.reduce((s,b)=>s+b.seconds,0),r.included);
  }
  assert.equal(label(1,10),'[-100, -90)');
  assert.equal(label(21,10),'≥ 100');
});

test('elapsed seconds and constant-speed shares survive 60 to 120 Hz',()=>{
  for(const rate of [60,120]){
    const elapsed=Array.from({length:rate+1},(_,i)=>i/rate);
    const r=calculate(elapsed.map(()=>-32),{elapsed,rate,distance:elapsed});
    close(r.bins[7].seconds,1); close(r.coverage,1);
  }
  const r=calculate([0,0,40],{elapsed:[0,.25,1]});
  close(r.bins[11].seconds,.25);close(r.bins[13].seconds,.75);
});

test('intersect time and distance within the same original interval',()=>{
  const r=calculate([-10,10,50],{},[.25,1.5],[.1,1.25]);
  close(r.included,1); close(r.bins[11].seconds,.75); close(r.bins[14].seconds,.25);
  assert.deepEqual(r.bins[11].intervals,[{i:1,lo:.25,hi:1}]);
  close(calculate([1,2],{distance:[20,20]},[20,21]).included,1);
});

test('exclude breaks, bad endpoints, reversals, missing ticks and clock failures once',()=>{
  const r=calculate([1,1,1,null,1,5,5,5,1],{elapsed:[0,1,4,5,6,7,7,8,9],
    distance:[0,1,2,3,4,5,6,5,7],sample:[0,1,2,3,4,5,6,7,9],breaks:[2,5]});
  close(r.included,1);close(r.invalid,2);close(r.gaps,6);close(r.coverage,1/9);
  assert.equal(r.clock,1);
  close(calculate([1,2],{channels:{v:{}}}).invalid,1);
  assert.equal(calculate([0]).coverage,null);
  assert.throws(()=>distribution({},'v',0,[]),RangeError);
});

test('evidence keeps original samples but withholds a gap or off-screen cursor',()=>{
  const {evidence}=require('../web/wheel-views.js');
  const r={sample:[5,6],distance:[10,11],elapsed:[0,1],cut:new Set(),
    channels:{LFshockVel:{values:[22,48]}}};
  for(const source of [{cursor:5,gap:true},{cursor:6},{cursor:7}]){
    const out=evidence({sources:[{cursor:5},source],order:['LFshockVel']},[r,r],(_,i)=>i===0);
    assert.equal(out.laps[0].channels.LFshockVel.cursor,22);
    assert.deepEqual(out.laps[1].channels.LFshockVel.values,[22]);
    assert.equal(out.laps[1].channels.LFshockVel.cursor,null);
    assert.equal(out.comparison.selected_minus_reference.LFshockVel,null);
  }
});

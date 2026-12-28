'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const SpotterFuel=require('../web/spotter-state.js');

function frame(t=0, progress=10.5){
  const car={car_idx:0,number:'12',driver_id:'101',driver:'Test driver',observed_pits:0,on_pit_road:false,track_surface:3,progress};
  return {collector_id:'collector',sequence:t+1,update_age_seconds:0,status:'connected',
    session:{id:'race',camera_car_idx:0,player_car_idx:0,spotter_revision:1,spotter_live:true,
      spotter_replay:false,elapsed_seconds:t/1000,fuel_capacity_litres:80},
    cars:[car,{...car,car_idx:1,number:'32',driver_id:'102'}]};
}
function widget(litres,extra={}){
  return {remaining_litres:litres,capacity_litres:80,display_unit:'l',
    last_litres_per_lap:2.1,session_litres_per_lap:2,...extra};
}
function ready(){
  const f=new SpotterFuel();
  f.receive(frame(),0);
  f.select('HUD');
  f.hud(widget(20),f.ticket(0),0);
  assert.equal(f.view(0,15,1).range,undefined);
  for(let t=1000;t<=5000;t+=1000)f.receive(frame(t,10.5+t/100000),t);
  assert.ok(f.hud(widget(19.9),f.ticket(5000),5000));
  return f;
}

test('A manual reading stays anchored to its lap position, ages and respects the reserve',()=>{
  const f=new SpotterFuel();
  assert.throws(()=>f.manual(10,2,0));
  f.receive(frame(),0);
  for(const values of [[81,2],[-1,2],[NaN,2],[1,0],[5,null],[12,51],[12,Infinity]])assert.throws(()=>f.manual(...values,0));
  f.manual(10,2,0);
  for(let t=1000;t<120000;t+=1000)f.receive(frame(t,10.5+t/100000),t);
  const result=f.view(119000,15,1);
  assert.equal(result.latest,14);
  assert.equal(result.arrival,1);
  assert.equal(result.targetBurn,10/5.5);
  assert.ok(result.low);
  assert.ok(Math.abs(result.range-3.81)<1e-8);
  assert.equal(f.view(119000,11,1).arrival,undefined);
  assert.equal(f.view(119000,15,-1).arrival,undefined);
  assert.equal(f.view(120000,15,1).range,undefined);
  f.manual(0,2,120000);
  assert.equal(f.view(120000,15,1).range,0);
  assert.ok(f.view(120000,15,1).low);
});

test('A delayed HUD result cannot replace a manual reading, including after another switch',()=>{
  const f=ready();
  const ticket=f.ticket(5100);
  f.select('Manual');
  f.manual(17,2,5200);
  assert.equal(f.hud(widget(19.8),ticket,5300),false);
  assert.equal(f.sample.remaining_litres,17);
  f.select('HUD');
  assert.equal(f.hud(widget(19.8),ticket,5400),false);
  assert.equal(f.sample,null);
});

test('The range follows live progress, while stale, repeated or frozen frames cannot revive it',()=>{
  const f=ready();
  const result=f.view(5000,15,1);
  assert.equal(result.latest,19);
  assert.ok(Math.abs(result.arrival-11)<1e-9);
  for(let t=6000;t<=23000;t+=1000){
    f.receive(frame(t,10.5+t/100000),t);
    if(t%5000===0)assert.equal(f.hud(widget(19.9,{last_litres_per_lap:3}),f.ticket(t),t),false);
  }
  assert.equal(f.sample.at,5000);
  assert.equal(f.view(23000,15,1).arrival,undefined);
  f.hud(widget(19.52),f.ticket(23000),23000);
  assert.equal(f.view(23000,15,1).valid,false);
  f.receive(frame(24000,10.74),24000);
  f.hud(widget(19.5),f.ticket(24000),24000);
  assert.ok(f.view(24000,15,1).valid);
  f.receive(frame(24000,10.74),25999);
  assert.equal(f.view(26001,15,1).valid,false);
});

test('Camera, session, collector, service, rewind, driver and stopped timing invalidate fuel',()=>{
  for(const change of [
    d=>d.session.id='new',d=>d.session.camera_car_idx=1,d=>d.session.camera_car_idx=null,
    d=>d.session.spotter_revision++,d=>d.session.spotter_replay=true,d=>d.session.spotter_live=false,
    d=>d.session.spotter_service=true,d=>d.session.finished=true,d=>d.session.player_car_idx=1,
    d=>d.cars[0].driver_id='new',d=>d.cars[0].on_pit_road=true,d=>d.cars[0].observed_pits++,
    d=>d.cars[0].number='17',d=>d.cars[0].progress=8,d=>d.cars[0].progress=null,
    d=>d.cars[0].progress+=1,d=>d.cars[0].track_surface=0,d=>d.status='stale',
    d=>d.update_age_seconds=2.5,d=>d.session.elapsed_seconds=1,d=>d.collector_id='replacement'
  ]){
    const f=ready(),ticket=f.ticket(5000),next=frame(6000,10.56);change(next);
    f.receive(next,6000);
    assert.equal(f.sample,null,String(change));
    assert.equal(f.hud(widget(19.8),ticket,6000),false);
    assert.equal(f.view(6000,15,1).latest,undefined);
    f.receive(frame(7000,10.57),7000);
    assert.equal(f.hud(widget(19.8),ticket,7000),false);
  }
});

test('A camera fallback cannot establish identity or lend the player tank to another car',()=>{
  const f=new SpotterFuel(),d=frame();
  d.session.camera_car_idx=null;
  f.receive(d,0);
  assert.throws(()=>f.ticket(0),/camera/);
  const next=frame(1000);
  next.session.camera_car_idx=1;
  f.receive(next,1000);
  assert.equal(f.capacity,null);
  f.manual(93,2,1000);
  assert.equal(f.sample.remaining_litres,93);
  f.select('HUD');
  assert.throws(()=>f.ticket(1000),/team car/);
});

test('Unrealistic changes, missing progress and stale OCR tickets suspend projections',()=>{
  for(const reading of [widget(26),widget(7),widget(19.8,{display_unit:'gal'}),
    widget(19.8,{capacity_litres:79}),widget(19.8,{session_litres_per_lap:12}),widget(-3),widget(NaN)]){
    const f=ready();
    f.receive(frame(6000,10.56),6000);
    assert.equal(f.hud(reading,f.ticket(6000),6000),false);
    assert.equal(f.view(6000,14,1).valid,false);
    assert.ok(f.issue);
  }
  const f=ready();
  const ticket=f.ticket(5000);
  for(let t=6000;t<=14000;t+=1000)f.receive(frame(t,10.5+t/100000),t);
  assert.equal(f.hud(widget(19.7),ticket,14000),false);
  assert.match(f.issue,/too slow/);
  f.hud(widget(19.7),f.ticket(14000),14000);
  f.receive(frame(15000,10.64),15000);
  assert.equal(f.hud(widget(19.6),f.ticket(15000),15000),false);
  assert.match(f.issue,/progress/);
});

test('A stopped simulation clock cannot stay live on new sequence numbers alone',()=>{
  const f=ready();
  for(let t=6000;t<=8000;t+=1000){
    const d=frame(t,10.55);
    d.session.elapsed_seconds=5;
    f.receive(d,t);
  }
  assert.equal(f.timing(8000),false);
  assert.equal(f.sample,null);
  f.receive(frame(9000,10.58),9000);
  assert.equal(f.timing(9000),true);
  assert.equal(f.view(9000,15,1).range,undefined);
});

test('Unconfirmed sessions and stale camera views cannot collect manual readings',()=>{
  for(const mutate of [d=>delete d.session.spotter_revision,d=>delete d.collector_id,
    d=>delete d.update_age_seconds,d=>d.session.spotter_live=false,d=>d.session.spotter_replay=true,
    d=>d.session.finished=true,d=>d.cars[0].on_pit_road=null,d=>d.cars[0].progress=null]){
    const f=new SpotterFuel(),d=frame();
    mutate(d);
    f.receive(d,0);
    assert.throws(()=>f.manual(10,2,0));
  }
});

'use strict';

// Pure timing and fuel decisions. Timestamps are milliseconds. No capture,
// storage or simulator calls here, so the same decisions run in offline tests.
class SpotterFuel {
  constructor(){
    this.mode='Manual';
    this.frame=null;
    this.key='';
    this.revision=0;
    this.sample=null;
    this.confirmed=false;
    this.issue='';
  }

  get car(){
    const s=this.frame?.session;
    if(!Number.isInteger(s?.camera_car_idx)||s.camera_car_idx<0)return null;
    return this.frame.cars.find(c=>c.car_idx===s.camera_car_idx)||null;
  }

  get team(){
    return !!this.car&&this.car.car_idx===this.frame.session.player_car_idx;
  }

  get capacity(){
    const litres=this.frame?.session.fuel_capacity_litres;
    return this.team&&Number.isFinite(litres)&&litres>0?litres:null;
  }

  reset(reason=''){
    this.revision++;
    this.sample=null;
    this.confirmed=false;
    this.issue=reason;
  }

  select(mode){
    if(!['Manual','HUD'].includes(mode))throw new Error('Choose Manual or HUD.');
    if(mode!==this.mode){this.reset();this.mode=mode;}
  }

  receive(data,now){
    const previous=this.frame;
    const elapsed=previous?.session?.elapsed_seconds;
    const before=this.car?.progress;
    const s=data.session;
    const same=previous&&previous.collector_id===data.collector_id&&previous.session.id===s.id;
    if(same&&data.sequence<previous.sequence)return false;
    const age=data.update_age_seconds;
    const stamp=Number.isFinite(age)&&age>=0?now-age*1000:-Infinity;
    const gap=this.key&&now-this.packetAt>2000;
    this.packetAt=same&&data.sequence===previous.sequence?Math.min(this.packetAt,stamp):stamp;
    if(!same||elapsed!==s.elapsed_seconds)this.clockAt=stamp;
    this.frame=data;
    const car=this.car;
    const key=car&&s.id&&data.collector_id?JSON.stringify([data.collector_id,s.id,s.spotter_revision,
      s.player_car_idx,car.car_idx,car.number,car.driver_id,car.driver,car.observed_pits]):'';
    let reason='';
    if(this.key&&key!==this.key)reason='Car, driver or stint changed. Take a new reading.';
    else if(this.key&&(gap||!this.timing(now)))reason='Live timing interrupted. Take a new reading.';
    else if(this.key&&(s.elapsed_seconds<elapsed||
        (Number.isFinite(before)&&Number.isFinite(car?.progress)&&
         (car.progress<before-.002||car.progress>before+.5))))reason='Lap position changed unexpectedly. Take a new reading.';
    else if(this.key&&(car?.on_pit_road!==false||s.spotter_service))reason='Pit service or pit road. Take a new reading after exit.';
    else if(this.sample&&this.block(now))reason=this.block(now);
    this.key=key;
    if(reason)this.reset(reason);
    return !!reason;
  }

  timing(now){
    const f=this.frame,s=f?.session;
    return !!s?.id&&!!f.collector_id&&Number.isInteger(f.sequence)&&f.status==='connected'&&
      s.spotter_live===true&&!s.spotter_replay&&Number.isFinite(s.elapsed_seconds)&&
      now>=this.packetAt&&now-this.packetAt<=2000&&now-this.clockAt<=2000;
  }

  block(now){
    const s=this.frame?.session, car=this.car;
    if(s?.spotter_replay)return 'Replay. Return to live timing for fuel projections.';
    if(!this.timing(now))return 'Waiting for fresh, normal-speed live timing.';
    if(!car||!this.key||!Number.isInteger(s.spotter_revision))return 'Waiting for a confirmed camera target.';
    if(s.finished)return 'Session finished. Fuel projections stopped.';
    if(this.team&&s.electric)return 'Fuel projections are unavailable for this car.';
    if(car.on_pit_road!==false||s.spotter_service)return 'Waiting for the car to leave pit road.';
    if(car.track_surface!==3||!Number.isFinite(car.progress)||car.progress<0)return 'Waiting for an on-track lap position.';
    if(this.mode==='HUD'&&!this.team)return 'Follow your team car to use HUD fuel. Manual readings can follow other cars.';
    return '';
  }

  ticket(now){
    const issue=this.block(now);
    if(issue)throw new Error(issue);
    return {revision:this.revision,key:this.key,source:this.mode,at:now,
      elapsed:this.frame.session.elapsed_seconds,progress:this.car.progress};
  }

  age(sample,now){
    if(!sample)return Infinity;
    return Math.max(now-sample.at,(this.frame.session.elapsed_seconds-sample.elapsed)*1000);
  }

  current(ticket,now){
    return ticket.revision===this.revision&&ticket.key===this.key&&ticket.source===this.mode&&
      now>=ticket.at&&!this.block(now);
  }

  manual(litres,burn,now){
    if(this.mode!=='Manual')throw new Error('Select Manual first.');
    const ticket=this.ticket(now);
    if(!Number.isFinite(litres)||litres<0||litres>Math.min(this.capacity??250,250))
      throw new Error('Check fuel remaining against the tank capacity.');
    if(!Number.isFinite(burn)||burn<.1||burn>50)throw new Error('Enter an average burn between 0.1 and 50 L/lap.');
    this.sample={...ticket,remaining_litres:litres,capacity_litres:this.capacity,session_litres_per_lap:burn};
    this.issue='';
    this.confirmed=true;
  }

  reject(message){
    this.reset(message);
    return false;
  }

  hud(value,ticket,now){
    if(this.mode!=='HUD'||!this.current(ticket,now))return false;
    if(this.age(ticket,now)>8000)return this.reject('Recognition was too slow. Refresh the widget.');
    const amount=value.remaining_litres, size=value.capacity_litres;
    if(!Number.isFinite(size)||size<1||size>250||!Number.isFinite(amount)||amount<0||amount>size||
       !['l','gal'].includes(value.display_unit)||
       [value.last_litres_per_lap,value.session_litres_per_lap].some(n=>n!=null&&(!Number.isFinite(n)||n<.1||n>50)))
      return this.reject('Invalid HUD values. Check the crop and units.');
    if(this.capacity&&(Math.abs(size-this.capacity)>Math.max(1.5,this.capacity*.05)||amount>this.capacity+.2))
      return this.reject('Tank size differs from the team car. Check the selected widget.');
    const prior=this.sample;
    if(prior){
      if(ticket.at<=prior.at)return false;
      if(prior.display_unit!==value.display_unit||Math.abs(prior.capacity_litres-size)>.25)
        return this.reject('Tank size or units changed. Check the selected widget.');
      const drop=prior.remaining_litres-amount;
      if(drop<0)return this.reject('Fuel increased. Check for a refill or a misread widget.');
      if(drop===0)return false; // A frozen reading cannot extend the age of a sample.
      const dt=ticket.elapsed-prior.elapsed, distance=ticket.progress-prior.progress;
      if(dt<=0||distance<=0)return this.reject('Fuel changed without forward progress. Verify the live window.');
      const burn=prior.session_litres_per_lap??prior.last_litres_per_lap;
      const maxDrop=burn?Math.max(.85,2.5*burn*distance+.5):Math.max(.85,.35*dt+.5);
      if(drop>maxDrop)return this.reject('Fuel fell too quickly. Check the reading and refresh.');
      if(prior.session_litres_per_lap&&value.session_litres_per_lap&&
         Math.abs(value.session_litres_per_lap-prior.session_litres_per_lap)>Math.max(.75,prior.session_litres_per_lap*.5))
        return this.reject('Average burn changed sharply. Verify the Usage column.');
      this.confirmed=this.age(prior,ticket.at)<18000;
    }else this.confirmed=false;
    this.sample={...value,...ticket};
    this.issue='';
    return true;
  }

  view(now,target,reserve){
    const p=this.sample;
    const age=this.age(p,now),burn=p?.session_litres_per_lap??p?.last_litres_per_lap;
    const limit=this.mode==='HUD'?18000:120000;
    const problem=this.block(now)||this.issue||
      (!p?(this.mode==='Manual'?'Enter a manual fuel reading.':'Select the Fuel widget to begin.') :
       age>=limit?(this.mode==='HUD'?'HUD reading unchanged or stale. Verify capture or use Manual.':'Manual reading expired. Enter current fuel.') :
       !this.confirmed?'Waiting for fuel to decrease as the car advances.':'');
    const output={problem,age,burn,valid:!problem};
    if(problem)return output;
    if(!burn)return {...output,hint:'Include a readable Usage column or enter average burn in Manual.'};
    // Anchor all estimates to progress at capture, even if OCR returned later.
    const progress=this.car.progress;
    const available=p.remaining_litres/burn;
    const range=Math.max(0,available-Math.max(0,progress-p.progress));
    output.range=range;
    if(!Number.isFinite(reserve)||reserve<0||reserve>5)return {...output,hint:'Enter a reserve from 0 to 5 laps.'};
    const latest=Math.floor(p.progress+available-reserve+1e-9);
    if(latest>progress)output.latest=latest;
    if(!Number.isInteger(target)||target>10000||target<=Math.max(progress,p.progress))
      return {...output,hint:latest<=progress?'No future lap fits the reserve. Check fuel now.':'Enter a future pit lap for the arrival estimate.'};
    const distance=target-p.progress;
    output.arrival=p.remaining_litres-distance*burn;
    output.targetBurn=p.remaining_litres/(distance+reserve);
    output.low=output.arrival<reserve*burn;
    output.hint=output.arrival<0?'Insufficient fuel at this burn. Choose an earlier stop.':
      output.low?'Arrival below reserve. Review the pit lap or burn target.':
      `Based on ${this.mode==='Manual'?'manual':p.session_litres_per_lap?'session average':'last lap'} burn at ${burn.toFixed(2)} L/lap.`;
    return output;
  }
}
if(typeof module!=='undefined')module.exports=SpotterFuel;

'use strict';
// Shared by the inspector and the independent recording check.
const Damper = (() => {
  const wings=10;
  function label(bin,width){
    const edge=wings*width;
    if(bin===0) return '< −'+edge;
    if(bin===2*wings+1) return '≥ '+edge;
    return '['+((bin-wings-1)*width)+', '+((bin-wings)*width)+')';
  }

  // Return the fraction of a sample interval inside a closed selection.
  function clip(a,b,[left,right]){
    if(a===b) return a>=left&&a<=right?[0,1]:[0,0];
    const x=(left-a)/(b-a), y=(right-a)/(b-a);
    return [Math.max(0,Math.min(x,y)),Math.min(1,Math.max(x,y))];
  }

  function distribution(row,key,width,bounds,time=null){
    if(!Number.isInteger(width)||width<1||width>1000) throw new RangeError('Invalid bin width');
    const {sample,elapsed,distance,rate}=row, values=row.channels[key].values;
    const cut=row.cut||new Set(row.breaks);
    const bins=Array.from({length:2*wings+2},()=>({seconds:0,intervals:[]}));
    let included=0, gaps=0, invalid=0, clock=0;
    for(let i=1;i<sample.length;i++){
      const a=elapsed[i-1], b=elapsed[i], dt=b-a;
      const x=distance[i-1], y=distance[i];
      // Disjoint spans can have entire excursions outside the requested corner.
      if(sample[i]!==sample[i-1]+1 && (x<bounds[0]&&y<bounds[0]||x>bounds[1]&&y>bounds[1])) continue;
      let [lo,hi]=clip(x,y,bounds);
      if(time){
        const [p,q]=clip(a,b,time);
        lo=Math.max(lo,p); hi=Math.min(hi,q);
      }
      if(hi<=lo) continue;
      if(!(dt>0)){clock++;continue;}
      const seconds=dt*(hi-lo);
      if(cut.has(i)||sample[i]!==sample[i-1]+1||dt>1.5/rate||y<x){gaps+=seconds;continue;}
      const u=values?.[i-1],v=values?.[i];
      if(!Number.isFinite(u)||!Number.isFinite(v)){invalid+=seconds;continue;}
      const speed=u/2+v/2;
      const index=Math.max(0,Math.min(bins.length-1,Math.floor(speed/width)+wings+1));
      const bin=bins[index];
      bin.seconds+=seconds; included+=seconds;
      bin.intervals.push({i,lo,hi});
    }
    const excluded=invalid+gaps;
    return {bins,included,excluded,invalid,gaps,clock,
      coverage:included+excluded>0?included/(included+excluded):null};
  }
  return {distribution,label,wings};
})();
if(typeof module!=='undefined') module.exports=Damper;

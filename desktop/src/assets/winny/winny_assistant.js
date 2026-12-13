// Winny sprite player. Usage: const w=new Winny(canvas,{base:'strips/',size:160}); w.set('thinking');
(function(g){
const META={"frameSize": 320, "gridSize": 40, "states": {"idle": {"frames": 5, "durations": [450, 450, 450, 450, 130], "loop": true}, "happy": {"frames": 4, "durations": [140, 140, 140, 140], "loop": true}, "thinking": {"frames": 4, "durations": [400, 400, 400, 400], "loop": true}, "listening": {"frames": 4, "durations": [220, 220, 220, 220], "loop": true}, "talking": {"frames": 4, "durations": [130, 130, 130, 130], "loop": true}, "working": {"frames": 4, "durations": [180, 180, 180, 180], "loop": true}, "sleeping": {"frames": 4, "durations": [500, 500, 500, 500], "loop": true}, "hover": {"frames": 4, "durations": [110, 110, 110, 110], "loop": true}, "error": {"frames": 6, "durations": [90, 90, 90, 90, 90, 500], "loop": true}, "approval": {"frames": 4, "durations": [220, 220, 220, 220], "loop": true}}};
class Winny{
 constructor(c,o={}){this.c=c;this.x=c.getContext('2d');this.size=o.size||160;this.base=o.base||'strips/';
  c.width=c.height=this.size;c.style.imageRendering='pixelated';this.x.imageSmoothingEnabled=false;
  this.imgs={};this.t=null;const names=Object.keys(META.states);let n=0;
  names.forEach(s=>{const i=new Image();i.onload=()=>{if(++n==names.length)this.set(o.state||'idle')};i.src=this.base+'winny_'+s+'_strip.png';this.imgs[s]=i});}
 // opt: {once:true, loops:1, then:'idle'} plays a state a few times, then switches
 set(s,opt={}){clearTimeout(this.t);this.state=s;this.f=0;this.loops=0;this.opt=opt;this.tick();}
 tick(){const m=META.states[this.state],fs=META.frameSize;
  this.x.clearRect(0,0,this.size,this.size);
  this.x.drawImage(this.imgs[this.state],this.f*fs,0,fs,fs,0,0,this.size,this.size);
  const d=m.durations[this.f];
  if(++this.f>=m.frames){this.f=0;this.loops++;
   if(this.opt.once&&this.loops>=(this.opt.loops||1))return this.set(this.opt.then||'idle');}
  this.t=setTimeout(()=>this.tick(),d);}
}
g.Winny=Winny;})(window);

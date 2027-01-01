// A decorative schematic of the studio, never used as project data.
function drawBoard(canvas) {
  const g = canvas.getContext("2d");
  const scale = 2.5;
  canvas.width = 640*scale; canvas.height = 304*scale;
  g.scale(scale,scale);
  function path(pts,col,w=1) {
    g.beginPath(); g.moveTo(...pts[0]);
    for(const p of pts.slice(1)) g.lineTo(...p);
    g.strokeStyle=col;g.lineWidth=w;g.stroke();
  }
  function dot(x,y,r,fill) {
    g.fillStyle=fill;g.beginPath();g.arc(x,y,r,0,Math.PI*2);g.fill();
  }
  function rect(x,y,w,h,r,fill,stroke,sw=1) {
    g.beginPath();g.roundRect(x,y,w,h,r);
    if(fill){g.fillStyle=fill;g.fill();}
    if(stroke){g.lineWidth=sw;g.strokeStyle=stroke;g.stroke();}
  }
  function grad(x,y,u,v,...stops){
    let s=g.createLinearGradient(x,y,u,v);
    stops.forEach((c,i)=>s.addColorStop(i/(stops.length-1),c));return s;
  }
  function text(s,x,y,size,color,weight=500){
    g.fillStyle=color;g.font=weight+" "+size+"px Consolas,monospace";g.fillText(s,x,y);
  }
  const cyan="#66f1d5",gold="#ffcf76",shadow="#061720",ink="#112433";
  const plane=z=>g.setTransform(.985*scale,-.39*scale,.86*scale,.488*scale,321*scale,(164-z)*scale);
  plane(-13);
  for(let i=-24;i<=24;i++) {
    let col=i%5?"#3eacaf1b":"#3eacaf30";
    path([[i*20,-540],[i*20,540]],col,.75);
    path([[-540,i*20],[540,i*20]],col,.75);
  }
  for(let x=-400;x<=400;x+=100)for(let y=-300;y<=300;y+=100){
    path([[x-3,y],[x+3,y]],"#68dfd999",.85);path([[x,y-3],[x,y+3]],"#68dfd999",.85);
  }
  [1,-1].forEach(d=>{
    g.save();g.scale(d,d);
    for(let i=0;i<7;i++){
      let a=165+i*6,b=-24+i*7;
      path([[104,b],[a,b],[a+58,58+b],[338,58+b]],i===2?"#59daca99":"#43bcbd46",1.4);
      dot(a+58,58+b,2.1,"#52e7d6b3");
    }
    for(let i=0;i<5;i++){
      let x=70-i*8,y=-140-i*5;
      path([[x,-90],[x,y],[x-82,y-82],[x-82,y-170]],i===4?"#83e8d580":"#55c7d349",1.1);
      dot(x,y,1.8,"#91ffebbb");
    }
    g.restore();
  });
  // Board volume and plated side wall.
  for(let i=0;i<9;i++) {
    plane(-26+i*1.8);rect(-157,-107,314,214,13,"#01061121");
  }
  for(let z=-10;z<0;z+=1){
    plane(z);
    rect(-157,-107,314,214,13,grad(-110,-80,90,110,"#102d3a","#21605c","#0c333d","#102b39"),z===-4?"#81c6b7":z===-9?"#268782":"#103338",1);
  }
  plane(0);
  const pcb=grad(-125,-90,118,95,"#237b78","#0c575a","#0c454b","#0a333e","#0c4e55");
  rect(-157,-107,314,214,13,pcb,"#7ce9cb",1.7);
  rect(-151,-101,302,202,10,null,"#83cfb4aa",.72);
  for(let i=0;i<4;i++){
    g.save();g.rotate(i*Math.PI/2);
    let l=i%2?83:136;
    for(let k=0;k<19;k++){
      let x=4.35*(k-9),q=k<9?-1:1,a=50+Math.abs(9-k)*2.1;
      let pts=[[x,32],[x,a],[x+q*12,a+12],[x+q*12,l-(k%3)*2]];
      path(pts,"#03222c",2.25);
      path(pts,k%5===0?"#6bcfb0":"#319f8f",1.18);
      dot(x+q*12,l-(k%3)*2,1.6,"#a8d5b5");dot(x+q*12,l-(k%3)*2,.85,shadow);
    }
    g.restore();
  }
  for(let q of [-1,1]){
    g.save();g.scale(q,q);
    for(let k=0;k<13;k++){
      let d=k*3;
      path([[78-d,87],[78-d,70],[100,48-d],[100,-59+d/3],[108+d,-67+d/3],[141,-67+d/3]],
       k%3===0?"#46bba8":"#228174",1.15);
      dot(78-d,87,1.45,gold);
    }
    for(let j=0;j<18;j++){
      let x=-112+j*13.2;
      for(let y of [-94,-84]){
        rect(x-4.3,y-4.3,8.6,8.6,1.8,"#123542","#acd8be",.48);
        dot(x,y,3.5,"#c79046");dot(x,y-.5,3.15,"#fada8c");dot(x,y,2.12,"#0b1725");
      }
      if(j%3===0)text(String(j+1).padStart(2,"0"),x-3,-75,4.6,"#d0f2e8");
    }
    for(let side of [-1,1]){
      const x=139*side,y=-89;
      dot(x,y,11,"#113438");dot(x,y,9,grad(x-8,y,x+10,y,gold,"#fff4c2","#ba803d",gold));
      dot(x,y,6,ink);dot(x,y+1,4.9,"#061321");
    }
    for(let k=0;k<9;k++) {
      let y=-63+15*k;
      rect(140,y,11,8,1.4,grad(140,y,151,y,"#cc7739","#ffecb2","#e6aa52"));
      path([[140,y+4],[132,y+4],[127,y+9],[115,y+9]],"#5ab697",1);
    }
    g.restore();
  }
  rect(-51,-51,102,102,3,null,"#c6edcf",1);
  for(let k=0;k<4;k++) {
    g.save();g.rotate(Math.PI*k/2);
    for(let i=-9;i<=9;i++){
      let x=i*4.3;
      rect(x-1.55,35,3.1,13,.45,grad(x,35,x,48,"#9b713c","#f8d895","#e8ab52"));
      rect(x-1,32,2,14,.45,grad(x,32,x,46,"#466677","#d0e8df","#758884","#fefbdb"));
    }
    g.restore();
  }
  function component(x,y,w,h,z,top,edge="#0c2028",r=1.2){
    plane(0);rect(x-3,y+2,w+4,h+1,r,"#02091280");
    for(let n=0;n<z;n+=1){plane(n);rect(x,y,w,h,r,edge);}
    plane(z);rect(x,y,w,h,r,top,"#c3fff648",.6);
  }
  function smd(x,y,w=13,h=6,t="tan"){
    const metal=grad(x,y,x,y+h,"#7f9898","#eef6ee","#829697");
    component(x,y,w,h,3,metal,"#39555c",.7);
    rect(x+2.4,y,w-4.8,h,.6,t==="tan"?"#c69862":"#1a2833");
  }
  for(let q of [-1,1]){
    for(let j=0;j<5;j++){
      smd(61*q-7,24*q-24+j*10,13,6,j%2?"dark":"tan");
      smd(82*q-6,-45*q-16+j*8,13,5,"dark");
    }
    for(let j=0;j<4;j++) smd(110*q-6,53*q-12+j*8,12,5.6);
    plane(0);
    text("R0"+(q+3),86*q-7,4*q+2,5.5,"#cce1d6");
  }
  plane(0);text("REV  A",60,69,6,"#caf6df");text("SWD",-127,-54,6,"#d2eddf");
  for(let i=0;i<7;i++){
    let y=7+i*4.1;
    for(let x of [78,103])rect(x,y,12,2.4,.2,"#e8c780");
  }
  component(85,4,23,31,7,"#263944","#081722");
  dot(89,8,1.5,"#96b2ad");
  component(-110,-2,26,18,6,"#bcc8bf","#3d5358",4);
  rect(-108,-.5,22,15,4,grad(-108,0,-90,7,"#cadbdd","#869d9f","#ced8d1"));
  text("8.000",-105,9,5.2,"#405359");
  for(let x of [83,95,107,119]){
    component(x,-65,7,13,4,"#dae3db","#495c62");
    rect(x,-63,7,9,.4,"#dec99b");
  }
  for(let x of [-105,-86]){
    component(x,31,15,16,7,"#a9babe","#324f56");
    dot(x+7.5,39,5,shadow);dot(x+7.5,39,3.6,"#25343e");
  }
  component(-155,-20,29,40,11,grad(-154,-20,-133,18,"#899e9f","#effbf7","#597381","#c8d7d8"),"#607c82",3);
  rect(-154,-15,2,29,1,"#273844");
  for(let y of [-13,9])rect(-146,y,6,4,.7,"#425861");
  for(let j=0;j<3;j++){
    let x=-122+j*14;
    component(x,-49,7,12,4,"#ced1b1","#333e44");
    g.shadowBlur=18;g.shadowColor=j?"#17ffbc":"#ffb43a";
    rect(x,-47,7,8,.7,j?"#5bffd7":"#ffbd56");g.shadowBlur=0;
  }
  // Ceramic package with a gold inlay and directional light.
  component(-39,-39,78,78,10,grad(-34,-35,28,29,"#435869","#172e41","#0b1c2b"),"#091a26",3);
  plane(11);rect(-35,-35,70,70,2,null,"#91b4c457",.75);
  dot(-30,-29,2.5,"#adc3bb");
  text("EDA",-24,4,27,"#e1eee7",700);
  text("STUDIO",-22,17,10,"#95bcba");
  plane(0);
}

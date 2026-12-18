import React, { useEffect, useRef, useState } from 'react';
import * as T from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { Minus, Plus, RotateCcw } from 'lucide-react';

const positions = [[-4.1,0],[-1.7,-2.7],[1.65,-2.7],[4.1,0],[1.65,2.7],[-1.7,2.7]];
const colors = [0xe0ffb3,0x94d9ff,0xb6adff,0x86e6d0,0xffcc8f,0xf4b6cf];

function makeStation(index) {
  const group = new T.Group();
  const tint = colors[index];
  function mesh(geo, color, x, y, z, glow = 0) {
    const obj = new T.Mesh(geo, new T.MeshStandardMaterial({color, emissive:color, emissiveIntensity:glow, roughness:0.32, metalness:0.21}));
    obj.position.set(x,y,z);
    group.add(obj);
    return obj;
  }
  function block(w,h,d,color,x,y,z,r=0.06,glow=0) {
    return mesh(new RoundedBoxGeometry(w,h,d,3,r),color,x,y,z,glow);
  }
  const disk = (r,h,color,y) => mesh(new T.CylinderGeometry(r,r,h,48),color,0,y,0);
  const dark = 0x193c39, white = 0xf7fff6;
  block(1.72,0.24,1.58,0x264740,0,0,0,0.11);
  const edge = block(1.58,0.09,1.44,tint,0,0.14,0,0.04,0.22);
  block(1.53,0.1,1.4,dark,0,0.21,0);
  if(index===0) {
    block(1.19,0.84,0.76,white,0,0.69,0);
    block(0.4,0.59,0.05,dark,0.23,0.57,0.39);
    block(0.39,0.35,0.05,0x7cbbb3,-0.28,0.65,0.39);
    for(let i=0;i<7;i++) block(0.185,0.19,0.98,i%2?white:0x80bb55,(i-3)*0.18,1.13,0.07).rotation.x=0.14;
  } else if(index===1) {
    for(let i=0;i<3;i++){
      block(1.12,0.23,0.84,white,0,0.43+i*0.3,0);
      block(0.64,0.06,0.04,dark,-0.09,0.43+i*0.3,0.42);
      block(0.07,0.07,0.06,0x00ceb0,0.39,0.43+i*0.3,0.42);
    }
  } else if(index===2) {
    block(1.1,0.28,1.1,tint,0,0.57,0);
    block(0.81,0.23,0.81,0x4b428f,0,0.8,0);
    const crystal=mesh(new T.OctahedronGeometry(0.41),tint,0,1.32,0,0.35);
    crystal.rotation.y=0.45;
    for(let i=-2;i<=2;i++) for(const k of [-1,1]){
      block(0.07,0.09,0.23,white,i*0.19,0.57,k*0.59);
      block(0.23,0.09,0.07,white,k*0.59,0.57,i*0.19);
    }
  } else if(index===3) {
    for(let i=0;i<3;i++){
      disk(0.52,0.23,tint,0.43+i*0.3);
      disk(0.48,0.06,dark,0.58+i*0.3);
    }
    disk(0.52,0.08,white,1.18);
  } else if(index===4) {
    const card=block(1.19,0.78,0.13,tint,0,0.77,0,0.08);
    card.rotation.x=-0.17;
    block(1.13,0.12,0.04,dark,0,0.97,0.06);
    block(0.29,0.15,0.04,white,-0.3,0.68,0.1);
    for(let i=0;i<3;i++)block(0.16,0.035,0.03,dark,0.01+i*0.19,0.51,0.13);
  } else {
    for(let i=0;i<3;i++){
      const x=(i-1)*0.46, y=i===1?0.85:0.63;
      block(0.41,0.46,0.44,tint,x,y-0.12,0,0.14);
      mesh(new T.SphereGeometry(0.225,24,16),white,x,y+0.3,0);
      block(0.31,0.11,0.09,dark,x,y+0.3,0.17);
    }
  }
  group.userData.edge=edge;
  return group;
}

export default function SystemScene({steps, selected, onSelect}) {
  const host = useRef(null), actions = useRef({}), active = useRef(selected);
  const [unsupported,setUnsupported] = useState(false);
  useEffect(()=>{active.current=selected; actions.current.render?.();},[selected]);
  useEffect(()=>{
    const el=host.current;
    let renderer;
    try { renderer = new T.WebGLRenderer({alpha:true,antialias:true}); }
    catch { setUnsupported(true); return; }
    el.prepend(renderer.domElement);
    renderer.domElement.setAttribute('aria-hidden','true');
    renderer.setPixelRatio(Math.min(2,window.devicePixelRatio));
    const world=new T.Scene(), camera=new T.OrthographicCamera(-6,6,4,-4,0.1,100);
    const sun=new T.DirectionalLight(0xfff8de,2.7);
    sun.position.set(4,10,6);
    world.add(sun,new T.HemisphereLight(0xeeffff,0x446d76,2));
    const grid=new T.GridHelper(32,40,0x45695f,0x2b5048);
    grid.material.transparent=true; grid.material.opacity=0.38;
    grid.position.y=-0.5;world.add(grid);
    const nodes=positions.map(([x,z],i)=>{
      const obj=makeStation(i);
      obj.position.set(x,0,z);
      world.add(obj);
      return obj;
    });
    const paths=[];
    positions.forEach(([x,z],i)=>{
      const [u,v]=positions[(i+1)%6];
      const curve=new T.CatmullRomCurve3([new T.Vector3(x,0,z),new T.Vector3((x+u)*0.56,0.12,(z+v)*0.56),new T.Vector3(u,0,v)]);
      const line=new T.Mesh(new T.TubeGeometry(curve,32,0.025,6,false),new T.MeshBasicMaterial({color:0x65978a}));
      const dot=new T.Mesh(new T.SphereGeometry(0.076,12,12),new T.MeshBasicMaterial({color:colors[i]}));
      world.add(line,dot);paths.push({curve,dot,line});
    });
    const labels=[...el.querySelectorAll('.map-label')];
    let yaw=0.17, zoom=1, drag, raf, visible=true;
    const motion=window.matchMedia('(prefers-reduced-motion: reduce)');
    const render=()=>{
      const w=el.clientWidth,h=el.clientHeight;
      if(!w||!h)return;
      const width=Math.max(12.8,8.7*w/h)/zoom;
      camera.left=-width/2;camera.right=width/2;
      camera.top=width*h/w/2;camera.bottom=-camera.top;
      camera.position.set(12*Math.sin(yaw),11,12*Math.cos(yaw));
      camera.lookAt(0,0.12,0);camera.updateProjectionMatrix();camera.updateMatrixWorld();
      nodes.forEach((node,i)=>{
        const picked=i===active.current;
        node.position.y=picked?0.25:0;
        node.userData.edge.material.emissiveIntensity=picked?1.1:0.15;
        const pt=node.position.clone();pt.y=-0.92;pt.project(camera);
        labels[i].style.left=((pt.x+1)*w/2)+'px';
        labels[i].style.top=((1-pt.y)*h/2)+'px';
        paths[i].line.material.color.setHex(picked?0xd4ff94:0x65978a);
      });
      renderer.render(world,camera);
    };
    const resize=new ResizeObserver(()=>{renderer.setSize(el.clientWidth,el.clientHeight,false);render();});
    resize.observe(el);
    const intersection=new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;});
    intersection.observe(el);
    let previous=0;
    const tick=(now)=>{
      if(visible && !document.hidden && !motion.matches && now-previous>42) {
        previous=now;
        paths.forEach(({curve,dot},i)=>dot.position.copy(curve.getPoint((now/4000+i/6)%1)));
        renderer.render(world,camera);
      }
      raf=requestAnimationFrame(tick);
    };
    actions.current={render,reset:()=>{yaw=0.17;zoom=1;render();},zoom:d=>{zoom=T.MathUtils.clamp(zoom+d,0.8,1.18);render();}};
    const canvas=renderer.domElement;
    canvas.onpointerdown=e=>{drag=[e.clientX,yaw];canvas.setPointerCapture(e.pointerId);};
    canvas.onpointermove=e=>{if(drag){yaw=drag[1]+(e.clientX-drag[0])*0.008;render();}};
    canvas.onpointerup=canvas.onpointercancel=()=>{drag=null;};
    render();raf=requestAnimationFrame(tick);
    return ()=>{cancelAnimationFrame(raf);resize.disconnect();intersection.disconnect();world.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});renderer.dispose();canvas.remove();actions.current={};};
  },[]);
  return <div className="sys-map">
    <div className="sys-map-top"><span>Architecture · {unsupported?'List view':'3D view'}</span>
      {!unsupported&&<div>{[[Minus,'Zoom out',()=>actions.current.zoom(-0.08)],[Plus,'Zoom in',()=>actions.current.zoom(0.08)],[RotateCcw,'Reset view',()=>actions.current.reset()]].map(([Icon,title,action])=><button key={title} aria-label={title} title={title} onClick={action}><Icon size={16}/></button>)}</div>}
    </div>
    <div className={'sys-canvas'+(unsupported?' sys-fallback':'')} ref={host}>
      {steps.map(([title],i)=><button key={title} className="map-label" aria-pressed={selected===i} onClick={()=>onSelect(i)}><b>0{i+1}</b>{title}</button>)}
    </div>
    <p>{unsupported?'WebGL unavailable. Select a component to explore its role.':'Drag to rotate • Select a label to inspect a component'}</p>
  </div>;
}

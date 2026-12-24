/* Core: state, helpers, shell, dialogs, simulated render queue. Pages live in pages.js */
const $=(q,e=document)=>e.querySelector(q),$$=(q,e=document)=>[...e.querySelectorAll(q)];
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const I=n=>`<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n]||''}</svg>`;
const mmss=s=>`${Math.floor(s/60)}:${String(Math.round(s%60)).padStart(2,'0')}`;
const cap=s=>s?s[0].toUpperCase()+s.slice(1):'';
const store={get(k,d){try{return JSON.parse(localStorage.getItem('avf-'+k))??d}catch{return d}},set(k,v){try{localStorage.setItem('avf-'+k,JSON.stringify(v))}catch{}}};

const TYPES={1:'Documentary',2:'Then vs now',3:'Movie',4:'ASMR'};
const ST={ok:['check','Approved'],rev:['eye','To review'],chg:['flag','Needs changes'],run:['refresh-cw','Rendering'],wait:['clock','Queued'],bad:['triangle-alert','Failed'],todo:['circle-dashed','Not started']};
const st=(k,t)=>`<span class="st ${k}">${I(ST[k][0])}${t??ST[k][1]}</span>`;

/* ---------- state (sample statuses over the real project) ---------- */
const {scenes:SC,shots:SH,chars:CH,props:PR,story:STORY,projects:PJ}=DATA;
SH.forEach(s=>{const n=s.n;s.st=n<=18?'ok':n===24?'chg':n===27?'bad':n<=28?'rev':n===29?'run':n<=31?'wait':'todo';s.take=s.takes;s.has=n<=28});
const S={sel:new Set(),shot:2,scene:'all',status:'all',q:'',tab:'direction',size:store.get('size',200),view:'grid',stale:false,script:STORY.script,
  pq:'',ptype:'all',pstat:'all',psort:'new',pview:'grid',playing:false,set:'providers',dirty:0,lib:'All',libq:'',asset:null,dir:'shots/default',log:0,qf:'now',clip:4,zoom:1,
  wiz:{step:0,type:1,start:'idea',idea:'',aspect:'16:9',dur:60,video:'r2v',auto:'script',sd:'documentary/default',sh:'default',maxshot:8}};
let QID=1;const Q=[
  {id:QID++,shot:29,t:'Shot 29',kind:'Video',st:'run',p:38,img:'s29'},{id:QID++,shot:30,t:'Shot 30',kind:'Video',st:'wait',p:0,img:'s30'},{id:QID++,shot:31,t:'Shot 31',kind:'Video',st:'wait',p:0,img:'s31'},
  {id:QID++,shot:27,t:'Shot 27',kind:'Video',st:'bad',p:0,img:'s27',err:'ComfyUI ran out of graphics memory',fix:'Try 480p, or the 4-step workflow. Both need less memory.'}];
const HIST=[25,26,28,23,22,21,20,19].map((n,i)=>({t:'Shot '+n,kind:'Video',img:'s'+n,took:[21,24,19,20,22,20,23,18][i],ago:`${3+i*2} min ago`}));
const shot=n=>SH.find(s=>s.n===n),count=k=>SH.filter(s=>s.st===k).length;
const running=()=>Q.filter(q=>q.st==='run'||q.st==='wait');

/* ---------- toasts, menus, dialogs ---------- */
function toast(t,undo){const e=document.createElement('div');e.className='toast';e.innerHTML=`<span>${esc(t)}</span>`;if(undo){const b=document.createElement('button');b.textContent='Undo';b.onclick=()=>{undo();e.remove()};e.append(b)}const T=$('#toasts');T.append(e);if(T.matches(':popover-open'))T.hidePopover();T.showPopover();setTimeout(()=>e.remove(),undo?7000:3800)}
function menu(a,items){const m=$('#menu');m.innerHTML=items.map((x,i)=>`<button data-mi="${i}" class="${x[3]||''}">${I(x[0])}${esc(x[1])}</button>`).join('');
  m.onclick=e=>{const b=e.target.closest('[data-mi]');if(b){m.hidePopover();items[b.dataset.mi][2]()}};m.showPopover();const r=a.getBoundingClientRect(),w=m.offsetWidth,h=m.offsetHeight;m.style.left=Math.max(8,Math.min(innerWidth-w-8,r.right-w))+'px';m.style.top=(r.bottom+h+8>innerHeight?r.top-h-6:r.bottom+6)+'px'}
function dlg(title,body,foot,wide){const d=$('#dlg');d.className=wide?'wide':'';d.setAttribute('aria-label',title);d.innerHTML=`<div class="dh"><h2>${esc(title)}</h2><span class="sp"></span><button class="b ic gh" data-act="close" aria-label="Close">${I('x')}</button></div><div class="db">${body}</div>${foot?`<div class="df">${foot}</div>`:''}`;if(!d.open)d.showModal()}
const closeDlg=()=>$('#dlg').close();
function ask(t,body,yes,fn){dlg(t,`<p class="m">${body}</p>`,`<span class="sp"></span><button class="b" data-act="close">Cancel</button><button class="b pri" id="yes">${yes}</button>`);$('#yes').onclick=()=>{closeDlg();fn()}}

/* ---------- shell ---------- */
const NAV=[['home','house','Home'],['projects','clapperboard','Projects'],['library','images','Library'],['queue','list-checks','Render queue'],['h','Creative setup'],['directors','book-open','Directors'],['workflows','workflow','Workflows'],['h','System'],['logs','scroll-text','AI activity'],['settings','settings','Settings']];
const STEPS=[['script','Script'],['cast','Cast and world'],['scenes','Scenes'],['shots','Shots'],['edit','Edit'],['publish','Publish']];
let route='home';
function shell(){
  const inP=STEPS.some(s=>'p-'+s[0]===route)||route==='p-settings',cur=inP||route==='new'?'projects':route;
  const n=running().length,bad=Q.filter(q=>q.st==='bad').length;
  $('#side').innerHTML=`<div class="brand"><i></i><span>AI Video Factory</span></div><button class="b pri" data-go="new" aria-label="New project" style="margin:0 0 10px">${I('plus')}<span>New project</span></button>`+
   NAV.map(x=>x[0]==='h'?`<h4>${x[1]}</h4>`:`<a href="#${x[0]}" ${cur===x[0]?'aria-current="page"':''} title="${x[2]}">${I(x[1])}<span>${x[2]}</span>${x[0]==='queue'&&(n||bad)?`<b class="cnt ${bad?'bad':''}">${n+bad}</b>`:''}</a>`).join('')+
   `<div class="sp"></div><a href="#changes" ${cur==='changes'?'aria-current="page"':''} title="About this draft">${I('info')}<span>About this draft</span></a>`;
  const nm=(NAV.find(x=>x[0]===route)||[])[2]||{new:'New project',changes:'About this draft'}[route];
  const crumb=inP?`<a href="#projects">Projects</a>${I('chevron-right')}<b class="clip">${esc(STORY.title)}</b>`:`<b>${nm||''}</b>`;
  $('#top').innerHTML=`<button class="b ic gh" id="burger" data-act="burger" aria-label="Menu">${I('menu')}</button><button class="b ic gh hide-m" data-act="slim" aria-label="Collapse sidebar">${I('panel-left')}</button><div class="crumb">${crumb}</div><span class="sp"></span>
   <button class="find" data-act="palette" aria-label="Search or run a command">${I('search')}<span>Search or run a command</span><span class="kbd">Ctrl K</span></button>
   <a class="b" href="#queue" id="qchip" style="text-decoration:none"></a>
   <button class="b" data-act="assistant" aria-pressed="${document.body.classList.contains('asst')}">${I('sparkles')}<span class="hide-m">Assistant</span></button>
   <button class="b ic gh" data-act="theme" aria-label="Switch light or dark">${I('sun')}</button>`;
  chip();
}
function chip(){const c=$('#qchip');if(!c)return;const r=Q.find(q=>q.st==='run'),n=running().length,bad=Q.filter(q=>q.st==='bad').length;
  c.innerHTML=r?`<span class="run" style="display:flex">${I('refresh-cw')}</span><span class="num">${esc(r.t)}, ${Math.round(r.p)}%</span><span class="m num hide-m">${n-1} waiting</span>`:bad?`<span class="bad" style="display:flex">${I('triangle-alert')}</span>${bad} failed`:`<span class="ok" style="display:flex">${I('check')}</span><span class="hide-m">Nothing rendering</span>`}

/* ---------- router ---------- */
const PAGES={};
function render(keep){
  const pg=$('#page'),keepers=['.scr','.body','#insp','.split>div'],pos=keep?[pg.scrollTop,...keepers.map(q=>$(q,pg)?.scrollTop)]:null;
  const f=document.activeElement,fid=keep&&f?.id,ss=fid&&f.selectionStart;
  pg.innerHTML=(PAGES[route]||PAGES.home)();shell();
  if(pos){pg.scrollTop=pos[0];keepers.forEach((q,i)=>{const e=$(q,pg);if(e&&pos[i+1])e.scrollTop=pos[i+1]})}
  if(fid&&$('#'+CSS.escape(fid))){const e=$('#'+CSS.escape(fid));e.focus();try{e.setSelectionRange(ss,ss)}catch{}}
}
function go(h){if(location.hash==='#'+h)render();else location.hash=h}
addEventListener('hashchange',()=>{const was=route;route=location.hash.slice(1)||'home';S.sel.clear();S.playing=false;document.body.classList.remove('menu');render();if(was!==route)$('#page').scrollTop=0});

/* ---------- queue simulation ---------- */
function enqueue(ns,kind){const old=ns.map(n=>[n,shot(n).st]);ns.forEach(n=>{const s=shot(n);const i=Q.findIndex(q=>q.shot===n&&q.st==='bad');if(i>=0)Q.splice(i,1);if(!Q.some(q=>q.shot===n&&(q.st==='run'||q.st==='wait')&&q.kind===kind))Q.push({id:QID++,shot:n,t:'Shot '+n,kind,st:'wait',p:0,img:'s'+n});s.st='wait'});
  S.sel.clear();render(1);toast(`${ns.length} ${ns.length>1?'items':'item'} added to the queue`,()=>{old.forEach(([n,o])=>{shot(n).st=o;const i=Q.findIndex(q=>q.shot===n&&q.st==='wait');if(i>=0)Q.splice(i,1)});render(1)})}
let paused=false;
setInterval(()=>{if(paused)return;let r=Q.find(q=>q.st==='run');
  if(!r){r=Q.find(q=>q.st==='wait');if(!r)return;r.st='run';shot(r.shot).st='run';if(!typing())render(1);return}
  r.p=Math.min(100,r.p+2.5);$$(`[data-prog="${r.shot}"]`).forEach(e=>e.style.width=r.p+'%');$$(`[data-pct="${r.shot}"]`).forEach(e=>e.textContent=Math.round(r.p)+'%');chip();
  if(r.p>=100){Q.splice(Q.indexOf(r),1);const s=shot(r.shot);if(s.has)s.takes++;s.take=s.takes;s.has=true;s.st='rev';HIST.unshift({t:r.t,kind:r.kind,img:r.img,took:20,ago:'Just now'});toast(`${r.t} is ready to review`);if(!typing())render(1)}
},600);
const typing=()=>/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName)&&document.activeElement.type!=='checkbox'&&$('#page').contains(document.activeElement);

/* ---------- command palette ---------- */
function palette(){const d=$('#pal');d.innerHTML=`<input id="palq" placeholder="Search projects, shots, settings, or type a command" autocomplete="off" aria-label="Search"><ul></ul>`;d.showModal();
  const cmds=[['plus','New project','new'],...NAV.filter(x=>x[0]!=='h').map(x=>[x[1],'Go to '+x[2],x[0]]),...STEPS.map(x=>['film',`${x[1]}: Sohni and Mahiwal`,'p-'+x[0]]),
   ...(window.SETS||[]).map(x=>['settings','Settings: '+x.t,()=>{S.set=x.id;go('settings')}]),...PJ.map(p=>['clapperboard',p.t,'p-shots']),...SH.map(s=>['video',`Shot ${s.n}: ${s.ip.slice(0,70)}`,()=>{S.shot=s.n;S.scene='all';go('p-shots')}])];
  let hits=[],on=0;const draw=()=>{const q=$('#palq').value.toLowerCase().trim();hits=(q?cmds.filter(c=>q.split(/\s+/).every(w=>c[1].toLowerCase().includes(w))):cmds.slice(0,12)).slice(0,40);on=Math.min(on,Math.max(0,hits.length-1));$('ul',d).innerHTML=hits.map((h,i)=>`<li><button class="${i===on?'on':''}" data-pi="${i}">${I(h[0])}<span class="clip" dir="auto">${esc(h[1])}</span></button></li>`).join('')||'<li class="m" style="padding:14px">No match. Try a project name, a shot number or a setting.</li>';$('.on',d)?.scrollIntoView({block:'nearest'})};
  const run=i=>{const h=hits[i];if(!h)return;d.close();typeof h[2]==='string'?go(h[2]):h[2]()};
  $('#palq').oninput=()=>{on=0;draw()};d.onkeydown=e=>{if(e.key==='ArrowDown'){on++;draw();e.preventDefault()}if(e.key==='ArrowUp'){on=Math.max(0,on-1);draw();e.preventDefault()}if(e.key==='Enter'){run(on);e.preventDefault()}};
  d.onclick=e=>{const b=e.target.closest('[data-pi]');if(b)run(+b.dataset.pi);else if(e.target===d)d.close()};draw();$('#palq').focus()}

/* ---------- assistant ---------- */
const MSG=[['a','I can see this project. One shot failed and one needs changes. Ask me to fix them, or tell me what to change in plain words.']];
function assistant(){$('#asst').innerHTML=`<div><div class="row pad" style="border-bottom:1px solid var(--line);padding:9px 14px">${I('sparkles')}<h3 class="sp">Assistant</h3><button class="b sm ic gh" data-act="asst-set" aria-label="Assistant settings">${I('settings')}</button><button class="b sm ic gh" data-act="assistant" aria-label="Close assistant">${I('x')}</button></div>
  <div class="msgs">${MSG.map(m=>`<div class="msg ${m[0]==='u'?'me':''}">${esc(m[1])}</div>`).join('')}</div>
  <form id="askf" style="padding:12px;border-top:1px solid var(--line);display:grid;gap:8px"><div class="row wrap">${['Fix the failed shot','Make scene 5 darker','Write a YouTube description'].map(x=>`<button type="button" class="b sm" data-say="${x}">${x}</button>`).join('')}</div><div class="row"><input id="askq" placeholder="Ask about this project" autocomplete="off" aria-label="Message"><button class="b ic pri" aria-label="Send">${I('send')}</button></div></form></div>`;const m=$('.msgs');m.scrollTop=1e6}
function say(t){MSG.push(['u',t]);assistant();setTimeout(()=>{MSG.push(['a','In the real app I would show you the exact changes here first, with Apply and Cancel buttons, before touching any shot.']);assistant()},500)}

/* ---------- global events ---------- */
const ACT={close:closeDlg,burger:()=>document.body.classList.toggle('menu'),slim(){document.body.classList.toggle('slim');store.set('slim',document.body.classList.contains('slim'))},
  theme(){const r=document.documentElement,l=r.dataset.theme!=='light';l?r.dataset.theme='light':delete r.dataset.theme;store.set('light',l)},palette,
  assistant(){const on=document.body.classList.toggle('asst');if(innerWidth<1750&&innerWidth>860&&!store.get('slim',false))document.body.classList.toggle('slim',on);assistant();shell()},'asst-set'(){S.set='assistant';go('settings')}};
document.addEventListener('click',e=>{
  if(document.body.classList.contains('menu')&&!e.target.closest('#side,#burger'))document.body.classList.remove('menu');
  if(e.target.id==='dlg')return closeDlg();
  const g=e.target.closest('[data-go]');if(g){closeDlg();return go(g.dataset.go)}
  const y=e.target.closest('[data-say]');if(y)return say(y.dataset.say);
  const t=e.target.closest('[data-toast]');if(t)return toast(t.dataset.toast);
  const a=e.target.closest('[data-act]');if(a&&ACT[a.dataset.act]){if(a.type!=='checkbox')e.preventDefault();ACT[a.dataset.act](a.dataset.x,a,e)}
});
document.addEventListener('submit',e=>{e.preventDefault();if(e.target.id==='askf'){const v=$('#askq').value.trim();if(v)say(v)}});
document.addEventListener('input',e=>{const k=e.target.dataset?.in;if(k&&IN[k])IN[k](e.target.value,e.target)});
document.addEventListener('change',e=>{const k=e.target.dataset?.ch;if(k&&IN[k])IN[k](e.target.type==='checkbox'?e.target.checked:e.target.value,e.target)});
const IN={};
document.addEventListener('keydown',e=>{
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();if(!$('#pal').open)palette();return}
  if((/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)&&e.target.type!=='checkbox')||e.ctrlKey||e.metaKey||e.altKey||$('#pal').open)return;
  if(window.KEYS)KEYS(e);
});

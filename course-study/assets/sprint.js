// Plan against approved content only. Never rewrite answers or predicted grades.
function chooseRound(pool,budget,mode,short,includeKnown){
 const eligible=pool.filter(x=>includeKnown||!done(x));
 const rows=eligible.map(x=>{
   const s=x.sprint;
   const compact=short&&!!s.brief;
   const cost=compact?s.brief_minutes:s.minutes;
   const weak=!!(stale(x)||get(x).wrong||get(x).state==='未掌握');
   const tier=grades.indexOf(x.level);
   const band=mode==='yield'&&tier<=1?0:tier;
   return {x,cost,compact,weak,band};
 });
 rows.sort((a,b)=>a.band-b.band||b.weak-a.weak||
   (mode==='yield'&&a.band===0?a.cost-b.cost:0));
 const chosen=[],later=[];
 let left=budget;
 for(const entry of rows){
   if(entry.cost>left){later.push(entry);continue}
   chosen.push(entry);left-=entry.cost;
 }
 return {chosen,later,left,budget,known:pool.length-eligible.length};
}
let round=null, proposal=null, filteredRows=[];
function clearRound(){
 if(round){reveal=round.oldReveal;hideFigures=round.oldHide;openSet.clear()}
 round=proposal=null;
 $('roundPreview').hidden=true;
 $('roundApply').hidden=true;
 $('roundExit').hidden=true;
 $('roundCopy').hidden=true;
 $('roundChoices').hidden=false;
 $('roundLog').textContent='';
 $('roundNote').textContent='';
}
function showProposal(partial=false){
 const input=$('budget'), minutes=input.valueAsNumber;
 if(!input.checkValidity()||!Number.isInteger(minutes)){input.reportValidity();return}
 const limited=$('filtered').checked;
 const pool=round?.pool||(limited?filteredRows:cards.filter(x=>major(x)&&inChapter(x,$('chapter').value)&&byType(x)));
 const r=proposal=chooseRound(pool,minutes,$('strategy').value,$('short').checked,$('known').checked);
 r.pool=pool;
 r.closed=$('closed').checked;
 if(r.closed)foldHints();
 $('roundCopy').hidden=true;
 $('roundLog').textContent='';
 r.scope=round?.scope||[$('chapter').value||'全课',$('questionType').value,limited?'当前筛选':'全部级别'].filter(Boolean).join(' · ');
 const priority=e=>['S','A+'].includes(e.x.level);
 const candidate=r.later.find(e=>priority(e)&&!done(e.x));
 const spare=minutes-r.chosen.filter(priority).reduce((sum,e)=>sum+e.cost,0);
 if(partial&&candidate&&spare>0){
   r.later=r.later.filter(e=>e!==candidate).concat(r.chosen.filter(e=>!priority(e)));
   r.chosen=r.chosen.filter(priority).concat({...candidate,cost:spare,partial:true,compact:false});
   r.left=0;
 }
 const scope=r.scope+' · '+(r.budget-r.left)+' / '+r.budget+' 分钟';
 $('roundNote').textContent=scope+' · '+r.chosen.length+' 题，暂缓 '+r.later.length+' 题，已掌握未排 '+r.known+' 题';
 const preview=$('roundPreview');preview.hidden=false;preview.replaceChildren();
 if(candidate&&spare>0)btn(preview,partial?'恢复整题方案':'用 '+spare+' 分钟口述 '+candidate.x.level+' '+candidate.x.qid+' 的一个得分点',()=>showProposal(!partial));
 if(r.chosen.length){
   const ol=el(preview,'ol');
   for(const {x,cost,compact,weak,partial} of r.chosen){
     const li=el(ol,'li');
     el(li,'b','',x.level+' · '+x.qid+'　'+(r.closed?x.type:x.title));
     el(li,'span','',cost+' 分钟'+(partial?' · 局部口述，不计掌握':compact?' · 精简':'')+(weak?' · 待补':''));
   }
 }else{
   el(preview,'p','',r.later.length?'剩余时间放不下整道题。最短需要 '+Math.min(...r.later.map(e=>e.cost))+' 分钟。可以增加时间或选择精简。':'该范围暂无待练的题。可以勾选已掌握题再排。');
 }
 if(r.later.length){
   const high=r.later.filter(e=>['S','A+'].includes(e.x.level));
   const warn=el(preview,'details');
   el(warn,'summary','',high.length?'有 '+high.length+' 道 S 或 A+ 暂缓，可能漏掉相关答题点。查看全部暂缓题':'查看本轮暂缓的题');
   warn.open=!r.closed&&high.length>0&&high.length<6;
   for(const {x,cost} of r.later)el(warn,'div','',x.level+' · '+x.qid+'　'+x.title+'　约 '+cost+' 分钟');
 }
 $('roundApply').hidden=!r.chosen.length;
 $('roundApply').textContent=r.later.length?'同意本轮暂缓并开始':'按此清单开始';
 $('roundExit').hidden=false;
 $('roundExit').textContent='取消预览';
 render();
}
function progressRound(){
 const spent=round.chosen.reduce((n,e)=>n+(round.tried.has(e.x.id)?e.cost:0),0);
 $('roundNote').textContent=round.scope+' · 已练 '+round.tried.size+' / '+round.chosen.length+' 题，预计还可用 '+(Math.max(0,round.budget-spent+round.adjustment))+' 分钟';
 $('roundLog').textContent='按已练题的预计用时扣减，可手动修正剩余时间。改排前先预览，暂缓只在本轮生效。';
 $('budget').value=Math.max(0,round.budget-spent+round.adjustment);
}
function beginRound(){
 if(!proposal)return;
 proposal.oldReveal=round?.oldReveal??reveal;proposal.oldHide=round?.oldHide??hideFigures;
 round=proposal;proposal=null;round.tried=new Set();round.adjustment=0;
 reveal=!round.closed;hideFigures=round.closed;
 if(round.closed)foldHints();
 round.lookup=new Map(round.chosen.map(e=>[e.x.id,e]));
 $('roundChoices').hidden=true;
 $('roundPreview').hidden=$('roundApply').hidden=true;
 $('roundExit').textContent='返回完整手册';
 $('roundCopy').hidden=false;
 view='全部重点';grade='';$('method').value=$('search').value='';
 if($('depth').value==='A')$('depth').value='B';
 openSet.clear();progressRound();render();
 $('planner').scrollIntoView({block:'start'});
}
function touched(x,patch){
 if(round&&round.lookup.has(x.id)&&Object.hasOwn(patch,'state')){
   if(patch.state)round.tried.add(x.id);else round.tried.delete(x.id);
   progressRound();
 }
 if(proposal&&Object.hasOwn(patch,'state'))clearRound();
}
function exportRound(){
 const text=['请按课程包 START_HERE.md 带我做本轮练习。自测时先出题等我作答，初学可先示范。这里的时间只估自测与核对。','课程　'+data.name+'　范围　'+round.scope,
 '清单已确认，仅本轮暂缓其他题。预计剩余 '+$('budget').value+' 分钟。已练的题先看结果。以我最新进度为准。',
 ...round.chosen.map(({x,cost,compact,partial})=>[x.qid,x.title,x.level,partial?'只口述一个得分点，不计掌握':compact?'精简':'完整',cost+' 分钟',round.tried.has(x.id)?'已练':'本轮未练',stale(x)?'需重核':get(x).state||'未评'].join('　'))];
 download(text.join('\n'),data.name+'_本轮带学清单.txt','text/plain');
}
function deltaItems(p){
 if(p.delta!==true)return p;
 const index=new Map(cards.filter(major).map(x=>[x.id,x]));
 const items=Object.create(null);
 for(const [k,v] of Object.entries(p.items)){
   const x=index.get(k);
   if(!x||v.qid!==x.qid||!matchesRevision(x,v.revision)||!['','掌握','未掌握'].includes(v.state))throw Error('增量题号或版本不符，请按本版会话接力表核对 '+k);
   if('wrong' in v&&typeof v.wrong!=='boolean'||'star' in v&&typeof v.star!=='boolean'||'note' in v&&typeof v.note!=='string')throw Error('错题或批注格式不符');
   const row={...get(x),qid:x.qid,revision:x.revision,state:v.state,updated:Date.now()};
   for(const field of ['wrong','star','note'])if(Object.hasOwn(v,field))row[field]=v[field];
   items[k]=row;
 }
 const out={version:1,course:data.id,items};
 if(p.chapter&&(!cards.some(x=>inChapter(x,p.chapter))||Object.keys(items).some(k=>!inChapter(index.get(k),p.chapter))))throw Error('增量所指章节不符');
 if(p.handoff!=null){
   if(typeof p.handoff!=='string')throw Error('请用文字写交接摘要');
   out.handoff=p.handoff;
   if(p.chapter)out.handoffs={[p.chapter]:p.handoff};
 }
 return out;
}
function mountPlanner(){
 if(!formal||!cards.some(major))return;
 $('planner').hidden=false;
 $('roundBuild').onclick=()=>showProposal();
 $('roundApply').onclick=beginRound;
 $('roundExit').onclick=()=>{
    if(proposal){
       proposal=null;
       if(round){
          $('roundPreview').hidden=$('roundApply').hidden=true;
          $('roundCopy').hidden=false;
          $('roundExit').textContent='返回完整手册';
          progressRound();
       }else clearRound();
       render();return;
    }
    $('questionType').value='';$('filtered').checked=false;
    clearRound();grade=$('questionType').value?'':firstLevel(cards.filter(x=>inChapter(x,$('chapter').value)));
    view='全部重点';render();
 };
 $('roundCopy').onclick=exportRound;
 for(const id of ['budget','strategy','known','short','closed','filtered'])$(id).oninput=()=>{
   if(proposal&&round){if($('budget').checkValidity())showProposal();else $('roundApply').hidden=true;return}
   if(proposal)clearRound();
   if(id==='closed'&&!round){
      reveal=!$('closed').checked;hideFigures=!reveal;openSet.clear();
      if(!reveal)foldHints();
   }
   if(!round)render();
   if(id==='budget'&&round&&$('budget').checkValidity()){
      const spent=round.chosen.reduce((n,e)=>n+(round.tried.has(e.x.id)?e.cost:0),0);
      round.adjustment=$('budget').valueAsNumber+spent-round.budget;
      progressRound();
   }
 };
}

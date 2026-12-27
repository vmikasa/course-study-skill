// Offline, no network. Run on any formal handout containing both S and A+.
const {chromium}=require(process.env.PLAYWRIGHT_CORE||'playwright-core');
const {pathToFileURL}=require('node:url');
const assert=require('node:assert/strict'),path=require('node:path');
(async()=>{
 const [file,dir]=process.argv.slice(2);
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXE||undefined,
  headless:true,args:['--disable-gpu','--disable-background-networking']});
 try{
 const page=await browser.newPage({offline:true,viewport:{width:1280,height:940}});
 const errors=[];page.on('pageerror',e=>errors.push(String(e)));
 page.setDefaultTimeout(6000);
 await page.goto(pathToFileURL(path.resolve(file)).href);
 const db=await page.locator('#db').evaluate(e=>JSON.parse(e.textContent));
 const tasks=db.cards.filter(c=>c.kind==='练习'&&db.grades.includes(c.level));
 const cost=x=>x.sprint.brief_minutes||x.sprint.minutes;
 const total=tasks.filter(x=>x.level==='S').reduce((n,x)=>n+cost(x),0);
 assert(total>0&&tasks.some(x=>x.level==='A+'));
 assert.equal(await page.locator('.answer:visible,figure:not([data-role=question]):visible,article .goal:visible').count(),0);
 for(const chapter of new Set(tasks.flatMap(x=>x.chapters))){
    await page.locator('#chapter').selectOption(chapter);
    assert.equal(await page.locator('.answer:visible,figure:not([data-role=question]):visible,article .goal:visible').count(),0);
 }
 await page.locator('#chapter').selectOption('');
 assert(await page.locator('#coursePlan').isHidden());
 assert.equal(await page.locator('#unit details[open],#practiceTip[open]').count(),0);
 await page.locator('#search').fill(tasks[0].qid);
 assert(await page.locator('#filtered').isChecked());
 await page.locator('#budget').fill('10080');
 const filtered=await page.locator('article').count();
 await page.locator('#roundBuild').click();
 assert.equal(await page.locator('#roundPreview li').count(),filtered);
 await page.locator('#roundExit').click();
 await page.locator('#search').fill('');
 const kind=page.locator('#questionType');
 const choices=await kind.locator('option').evaluateAll(opts=>opts.map(o=>o.value).filter(Boolean));
 const selected=choices.find(t=>tasks.some(c=>c.type?.includes(t)&&c.level!=='S')&&tasks.some(c=>!c.type?.includes(t)));
 if(selected){
   await kind.selectOption(selected);
   await page.locator('#budget').fill('10080');
   await page.locator('#roundBuild').click();
   assert((await page.locator('#roundNote').innerText()).includes(selected));
   await page.locator('#roundApply').click();
   assert.equal(await page.locator('article').count(),tasks.filter(c=>c.type?.includes(selected)).length);
   assert(await page.locator('#practiceTip').isHidden());
   await page.locator('#roundExit').click();
   assert.equal(await kind.inputValue(),'');
 }
 await page.locator('#budget').fill(String(total));
 await page.locator('#roundBuild').click();
 assert(!await page.locator('#list').isVisible());
 assert.equal(await page.locator('#roundPreview li').count(),tasks.filter(x=>x.level==='S').length);
 await page.locator('#roundApply').click();
 const first=page.locator('article').first();
 const count=async s=>page.locator(s).count();
 assert.equal(await count('.answer:visible,article .goal:visible,article .reason:visible,figure:not([data-role=question]):visible,article h3:visible'),0);
 assert.equal(await count('article .prompt>p:visible'),tasks.filter(x=>x.level==='S').length);
 await first.locator('.prompt>button').click();
 assert.equal(await count('.answer:visible'),1);
 const orig=Number(await page.locator('#budget').inputValue());
 await first.locator('footer').getByRole('button',{name:'掌握',exact:true}).click();
 const remainder=Number(await page.locator('#budget').inputValue());
 assert(remainder<orig);
 await page.locator('#roundBuild').click();
 await page.locator('#roundExit').click();
 assert.match(await page.locator('#roundNote').innerText(),/已练 1 /);
 assert.equal(Number(await page.locator('#budget').inputValue()),remainder);
 await page.locator('#roundExit').click();
 await page.locator('#roundBuild').click();
 assert.equal(await count('#roundPreview li'),tasks.filter(x=>x.level==='S').length-1);
 await page.locator('#roundExit').click();
 await page.locator('#budget').fill('30');
 await page.selectOption('#strategy','yield');
 await page.locator('#roundBuild').click();
 await page.locator('#planner').scrollIntoViewIfNeeded();
 await page.screenshot({path:path.join(dir,'round-preview.png')});
 const times=await page.locator('#roundPreview li span').allTextContents();
 assert(times.reduce((n,t)=>n+parseInt(t),0)<=30);
 await page.locator('#roundApply').click();
 assert.equal(await count('article:visible'),times.length);
 await page.setViewportSize({width:375,height:812});
 await page.locator('#planner').evaluate(n=>n.scrollIntoView({block:'start'}));
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.screenshot({path:path.join(dir,'round-mobile.png')});
 await page.locator('#roundExit').click();
 await page.locator('#closed').uncheck();
 await page.locator('#short').uncheck();
 await page.locator('#known').check();
 await page.locator('#budget').fill('10080');
 await page.locator('#roundBuild').click();await page.locator('#roundApply').click();
 assert.equal(await count('.answer:visible'),tasks.length);
 assert.equal(await count('details.full'),0);
 const sessions=Object.create(null);for(const x of tasks)(sessions[x.chapters[0]]??=[]).push(x);
 const handoffs={}, done={};
 const upload=async payload=>{
   const next=page.waitForEvent('dialog');
   await page.locator('#file').setInputFiles({name:'chapter.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(payload))});
   const dialog=await next;
   const msg=dialog.message();
   await dialog.accept();
   return msg;
 };
 for(const [chapter,list] of Object.entries(sessions)){
   const x=list[0];const handoff=handoffs[chapter]='继续 '+x.qid;
   const delta={course:db.id,delta:true,version:1,chapter,handoff,items:{[x.id]:{qid:x.qid,state:'未掌握',star:true,revision:x.revision}}};
   assert.match(await upload(delta),/更新/);
   done[x.id]=x;
   delta.items[x.id].revision='wrong';
   assert.match(await upload(delta),/无法导入/);
   delta.items[x.id].revision=x.revision;
   delta.chapter='not-a-real-chapter';
   assert.match(await upload(delta),/无法导入/);
   await page.locator('#chapter').selectOption(chapter);
   assert((await page.locator('#unit').innerText()).includes(handoff));
 }
 const filePromise=page.waitForEvent('download');
 await page.locator('#save').click();
 const merged=JSON.parse(require('node:fs').readFileSync(await (await filePromise).path(),'utf8'));
 assert.deepEqual(merged.handoffs,handoffs);
 for(const key in done){
    assert.equal(merged.items[key].state,'未掌握');
    assert(merged.items[key].star);
 }
 console.log('PASS separate chapter imports, rejected invalid data, merged summaries',Object.keys(sessions).length);
 assert.deepEqual(errors,[]);
 console.log('PASS sprint selection, closed practice, study mode, time update, replan, mobile', {total, remainder,chosen:times.length});
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

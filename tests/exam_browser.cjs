// Run against a formal handout (synthetic fixtures or a private local test).
const {chromium}=require(process.env.PLAYWRIGHT_CORE||"playwright-core");
const {pathToFileURL}=require('node:url');
const path=require('node:path'), assert=require('node:assert/strict');
(async()=>{
  const [file,dir]=process.argv.slice(2);
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXE||undefined,
    headless:true,args:['--disable-gpu','--disable-background-networking']});
  try {
    const page=await browser.newPage({viewport:{width:1360,height:950},offline:true});
    const errors=[];
    page.on('pageerror',e=>errors.push(String(e)));
    page.setDefaultTimeout(5000);
    await page.goto(pathToFileURL(path.resolve(file)).href);
    const db=await page.locator('#db').evaluate(e=>JSON.parse(e.textContent));
    const tasks=db.cards.filter(x=>x.kind==='练习'&&['S','A+','A','B'].includes(x.level));
    const primary=tasks.filter(x=>x.level===tasks[0].level);
    const count=async (s,n)=>assert.equal(await page.locator(s).count(),n,s);
    const click=async (s,t)=>page.locator(s).getByRole('button',{name:t,exact:true}).click();
    assert(db.formal);
    assert(!db.cards.some(x=>['C','D'].includes(x.level)));
    await count('article',primary.length);
    const prior={version:1,course:db.id,items:{[primary[0].id]:{state:'掌握',revision:'previous'}}};
    const confirmation=page.waitForEvent('dialog');
    await page.locator('#file').setInputFiles({name:'prior.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(prior))});
    await (await confirmation).accept();
    await page.getByText('题意或要求已更新，请重新判断掌握状态。').first().waitFor();
    const questions=xs=>xs.flatMap(x=>x.images).filter(im=>im.role==='question').length;
    await count('.answer:visible,figure:not([data-role=question]):visible,article .goal:visible',0);
    await count('figure:visible',questions(primary));
    const kinds=page.locator('#questionType');
    const types=await kinds.locator('option').evaluateAll(rows=>rows.map(o=>o.value).filter(Boolean));
    const alt=types.find(t=>tasks.some(x=>x.level!==primary[0].level&&x.type?.includes(t)))||types[0];
    if(alt){
      await kinds.selectOption(alt);
      await count('article',tasks.filter(c=>c.type?.includes(alt)).length);
      await count('.answer:visible,figure:not([data-role=question]):visible',0);
      await count('figure:visible',questions(tasks.filter(c=>c.type?.includes(alt))));
      await kinds.selectOption('');
      await click('#levels',primary[0].level);
      await count('article',primary.length);
    }
    if(db.roadmap.chapters.length===1&&db.roadmap.chapters[0].practice_tip){
      assert(await page.locator('#practiceTip').isVisible());
      assert((await page.locator('#practiceTip').textContent()).includes(db.roadmap.chapters[0].practice_tip));
    }
    await page.locator('#show').click();
    await count('.answer:visible',primary.length);
    await count('.answer li',primary.reduce((n,c)=>n+c.points.length,0));
    await page.screenshot({path:path.join(dir,'manual.png')});
    await page.locator('#show').click();
    await count('.answer:visible',0);
    await page.locator('article .prompt>button').first().click();
    await count('.answer:visible',1);
    await count('figure:visible',primary[0].images.length+questions(primary.slice(1)));
    if(primary[0].images.length){
      await page.locator('figure img').first().click();
      await page.locator('#full').click();
      assert(await page.locator('#full.native').isVisible());
      await page.keyboard.press('Escape');
      await page.locator('article .prompt>button').first().click();
      await count('figure:visible',questions(primary));
    }
    await page.locator('#show').click();
    await click('#levels','全部');
    await count('.answer:visible',tasks.length);
    if(tasks.some(x=>x.variant)){
      await page.locator('.answer details summary').first().click();
      assert.equal(await page.locator('.answer details[open]').count(),1);
    }
    if(tasks.some(x=>x.images.length)){
      if(await page.locator('#diagrams').isVisible()){
        await page.locator('#diagrams').click();
        await count('figure[data-role=reference]:visible',0);
        await page.locator('#diagrams').click();
      }
      await count('figure:visible',tasks.flatMap(x=>x.images).length);
      await page.locator('figure img').first().click();
      assert(await page.locator('#zoom').isVisible());
      await page.keyboard.press('Escape');
      assert(await page.evaluate(async()=>{for(const img of document.images) if(img.src){img.loading='eager';await img.decode();if(!img.naturalWidth)return false}return true}));
    }
    for(const grade of new Set(tasks.map(x=>x.level))){
      await click('#levels',grade);
      await count('article',tasks.filter(x=>x.level===grade).length);
    }
    await click('#levels','全部');
    await page.setViewportSize({width:375,height:815});
    assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth));
    await page.screenshot({path:path.join(dir,'manual-mobile.png')});
    await page.locator('#search').fill(tasks.at(-1).qid);
    assert((await page.locator('article h3').allTextContents()).includes(tasks.at(-1).title));
    await page.locator('#search').fill(tasks.at(-1).title);
    assert(await page.locator('article').count()>=1);
    assert.deepEqual(errors,[]);
    console.log('PASS offline manual, forecasts, answer checks, replay and mobile width');
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

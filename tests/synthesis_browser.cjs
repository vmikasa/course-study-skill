const {chromium}=require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const {pathToFileURL}=require('node:url');
const path=require('node:path'),assert=require('node:assert/strict');
(async()=>{
  const [file,dir]=process.argv.slice(2);
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXE||undefined,
    args:['--disable-gpu','--disable-background-networking'],headless:true});
  try {
    const page=await browser.newPage({viewport:{width:1340,height:960},offline:true});
    const errors=[];
    page.on('pageerror',x=>errors.push(String(x)));
    page.setDefaultTimeout(5000);
    await page.goto(pathToFileURL(path.resolve(file)).href);
    const db=await page.locator('#db').evaluate(e=>JSON.parse(e.textContent));
    const route=db.roadmap;
    assert(route);
    const major=x=>x.kind==='练习' && ['S','A+','A','B'].includes(x.level);
    const count=async rows=>assert.equal(await page.locator('article').count(),rows.length);
    const initial=db.cards.filter(major);
    await count(db.formal?initial.filter(x=>x.level===initial[0].level):initial);
    assert.equal(await page.locator('.routeLine').count(),route.chapters.length);
    assert.equal(await page.locator('.routeLine button').count(),route.chapters.filter(s=>s.coverage!=='缺资料').length);
    for(const [w,h] of [[1340,960],[390,844]]){
      await page.setViewportSize({width:w,height:h});
      await page.screenshot({path:path.join(dir,'全课-'+w+'.png')});
      assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth));
    }
    if(await page.locator('#coursePlan').isHidden())await page.locator('#fold').click();
    await page.locator('.routeLine button').first().click();
    assert(await page.locator('#unit').isVisible());
    for(const section of route.chapters.filter(s=>s.coverage!=='缺资料')){
      await page.selectOption('#chapter',section.title);
      const scoped=db.cards.filter(x=>x.chapters.includes(section.title));
      for(const [name,rows] of [['全部重点',scoped.filter(major)],['其他范围',scoped.filter(x=>!major(x))]]){
        await page.locator('#views button').filter({hasText:name}).click();
        await count(rows);
        assert.deepEqual(await page.locator('article h3').allTextContents(),rows.map(x=>x.title));
        assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth));
      }
    }
    await page.selectOption('#chapter','');
    await page.locator('#views button').filter({hasText:'全部重点'}).click();
    await page.setViewportSize({width:1340,height:960});
    if(db.cards.some(x=>major(x)&&x.images.length)){
      if(!db.formal&&await page.locator('#diagrams').isVisible())await page.locator('#diagrams').click();
      assert.equal(await page.locator('figure:not([data-role=question]):visible').count(),0);
      if(await page.locator('#diagrams').isVisible())await page.locator('#diagrams').click();
      if(!await page.locator('figure:visible').count())await page.locator('article').filter({hasText:'课件图 ×'}).first().locator('.prompt>button').click();
      await page.locator('figure img').first().click();
      assert(await page.locator('#zoom').isVisible());
      await page.keyboard.press('Escape');
    }
    await page.locator('#show').click();
    assert.equal(await page.locator('.answer:visible').count(),db.cards.filter(major).length);
    await page.screenshot({path:path.join(dir,'读题.png')});
    assert.deepEqual(errors,[]);
    console.log('PASS offline chapter navigation, scoped filters, figures, answers and narrow screen');
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

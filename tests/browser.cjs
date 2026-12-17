const {chromium}=require(process.env.PLAYWRIGHT_CORE||"playwright-core");
const fs=require('node:fs'),path=require('node:path'),{pathToFileURL}=require('node:url'),assert=require('node:assert/strict');
(async()=>{
 const folder=path.resolve(process.argv[2]), dest=path.resolve(process.argv[3]);
 const file=fs.readdirSync(folder).find(f=>f.endsWith('.html'));
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXE||undefined,headless:true,args:['--disable-gpu','--disable-background-networking']});
 try{
 const page=await browser.newPage({viewport:{width:1360,height:900},offline:true});
 page.setDefaultTimeout(15000);
 const errors=[];
 page.on('pageerror',e=>{errors.push(String(e)); console.error(e)});
 page.on('console',msg=>{if(msg.type()==='error') errors.push(msg.text())});
 page.on('dialog',d=>d.accept());
 await page.goto(pathToFileURL(path.join(folder,file)).href);
 await page.screenshot({path:path.join(dest,'desktop.png')});
 assert.deepEqual(errors,[]);
 assert.equal(await page.locator('article').count(),4);
 const first=page.locator('article').first();
 const click=async (scope,name)=>scope.getByRole('button',{name,exact:true}).click();
 await click(first,'查看答案');
 assert.ok(await first.locator('.answer').isVisible());
 await click(first,'掌握');
 await click(first,'☆ 收藏');
 await first.locator('details').last().locator('summary').click();
 await first.locator('textarea').fill('复习数字');
 await page.reload();
 assert.equal(await page.locator('#percent').textContent(),'25%');
 assert.equal(await first.locator('textarea').inputValue(),'复习数字');
 await page.selectOption('#method','识图');
 await page.locator('figure img').first().click();
 assert.ok(await page.locator('#zoom').isVisible());
 await page.keyboard.press('Escape');
 await page.selectOption('#method','');
 await page.locator('#search').fill('单位');
 assert.ok(await page.locator('article').count()>0);
 await page.locator('#search').fill('');
 const download=page.waitForEvent('download');
 await page.locator('#save').click();
 const f=path.join(dest,'browser-progress.json');
 await (await download).saveAs(f);
 await click(first,'未掌握');
 await page.locator('#file').setInputFiles(f);
 await page.waitForFunction(()=>document.getElementById('percent').textContent==='25%');
 await page.setViewportSize({width:375,height:815});
 await page.screenshot({path:path.join(dest,'mobile.png')});
 assert.ok(await page.evaluate(()=>document.body.scrollWidth<=innerWidth));
 await page.selectOption('#depth','A');
 assert.equal(await page.locator('.answer').count(),0);
 if(process.argv[4]&&process.argv[5]){
   async function useVersion(dir) {
     const file=fs.readdirSync(dir).find(x=>x.endsWith('.html'));
     await page.goto(pathToFileURL(path.resolve(dir,file)).href);
     assert.ok(await page.evaluate(()=>document.body.scrollWidth<=innerWidth));
   }
   await useVersion(process.argv[4]);
   assert.equal(await page.locator('article').count(),4);
   assert.equal(await page.locator('#percent').textContent(),'25%');
   assert.ok(await page.getByText('待核　题型未确认',{exact:true}).isVisible());
   await page.locator('#views button').filter({hasText:'待核事项'}).click();
   await page.locator('#search').fill('资料不全');
   assert.equal(await page.locator('article').count(),1);
   assert.equal(await page.locator('article .answer').count(),0);
   assert.equal(await page.locator('article footer').count(),0);
   assert.equal(await page.locator('#show').isVisible(),false);
   assert.equal(await page.getByText('资料不全，缺原图',{exact:false}).count(),1);
   await page.screenshot({path:path.join(dest,'partial-mobile.png')});
   await useVersion(process.argv[5]);
   assert.ok(await page.getByText('考试可带直尺',{exact:true}).isVisible());
   assert.equal(await page.locator('article').count(),0);
   assert.equal(await page.locator('#show').isVisible(),false);
   assert.equal(await page.locator('#save').isVisible(),false);
   await page.screenshot({path:path.join(dest,'notice-mobile.png')});
   console.log('PASS partial materials, scope, mastery, notice only');
 }
 assert.deepEqual(errors,[]);
 console.log('PASS desktop, mobile, offline, filters, answer, image, note, progress import/export');
 } finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});

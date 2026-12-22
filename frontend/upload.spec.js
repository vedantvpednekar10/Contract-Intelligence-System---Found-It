import {test,expect} from '@playwright/test'
import {execFileSync} from 'node:child_process'
test.use({channel:'chrome',baseURL:'http://127.0.0.1:5173'})
test('PDF lifecycle', async ({page})=>{
 const buffer=execFileSync('../backend/.venv/Scripts/python.exe',['-c',"import pymupdf,sys; d=pymupdf.open(); d.new_page().insert_text((72,72),'Test document'); sys.stdout.buffer.write(d.tobytes())"])
 await page.goto('/')
 await expect(page.getByRole('button',{name:'Choose PDF',exact:true})).toBeVisible()
 await page.setViewportSize({width:1536,height:864})
 await page.screenshot({path:'test-results/desktop.png'})
 await page.setViewportSize({width:375,height:750})
 await page.screenshot({path:'test-results/mobile.png'})
 const choose=async(name,data=buffer)=>page.locator('input[type=file]').setInputFiles({name,mimeType:'application/pdf',buffer:data})
 await choose('sample.pdf')
 await expect(page.getByText('sample.pdf')).toBeVisible()
 await page.reload()
 await expect(page.getByText('sample.pdf')).toBeVisible()
 await choose('bad.pdf',Buffer.from('invalid'))
 await expect(page.getByRole('alert')).toBeVisible()
 await expect(page.getByText('sample.pdf')).toBeVisible()
 await expect(page.getByText(/1 page . 2 words/)).toBeVisible()
 const dataTransfer=await page.evaluateHandle(bytes=>{
   const transfer=new DataTransfer()
   transfer.items.add(new File([new Uint8Array(bytes)],'new.pdf',{type:'application/pdf'}))
   return transfer
 },Array.from(buffer))
 await page.locator('#workspace').dispatchEvent('drop',{dataTransfer})
 await expect(page.getByText('new.pdf')).toBeVisible()
 page.on('dialog',d=>d.accept())
 await page.getByText('Remove',{exact:true}).click()
 await expect(page.getByRole('button',{name:'Choose PDF',exact:true})).toBeVisible()
})


test('themes and sample',async ({page})=>{
 await page.goto('/')
 for(const name of ['Research','Blueprint','Newsprint']){
   await page.getByText(name,{exact:true}).click()
   await expect(page.getByText(name,{exact:true})).toHaveAttribute('aria-pressed','true')
 }
 await page.getByText('Try a sample',{exact:false}).click()
 await expect(page.getByText('The reading room.pdf')).toBeVisible()
})


test('PDF viewer',async ({page})=>{
 const file=process.env.VIEWER_TEST_FILE
 const sample=execFileSync('../backend/.venv/Scripts/python.exe',['-c',"import pymupdf,sys; d=pymupdf.open(); [d.new_page().insert_text((72,72),str(i)) for i in range(3)]; sys.stdout.buffer.write(d.tobytes())"])
 await page.goto('/')
 const input=page.locator('input[type=file]')
 await input.setInputFiles(file||{name:'pages.pdf',mimeType:'application/pdf',buffer:sample})
 const first=page.getByLabel('PDF page 1',{exact:true})
 let canvas=first
 await expect(canvas).toBeVisible({timeout:15000})
 const frame=page.locator('.sheet-view')
 await frame.scrollIntoViewIfNeeded()
 const box=await frame.boundingBox()
 const x=box.x+box.width*.55,y=box.y+box.height*.45
 await page.mouse.move(x,y)
 const start=await first.boundingBox()
 await page.mouse.wheel(0,start.height+14)
 await expect(page.getByLabel('Page number')).toHaveValue('2')
 await page.mouse.wheel(0,-start.height-14)
 await expect(page.getByLabel('Page number')).toHaveValue('1')
 await expect.poll(()=>frame.evaluate(el=>el.scrollTop)).toBeLessThan(2)
 const wheel=deltaY=>frame.dispatchEvent('wheel',{ctrlKey:true,clientX:x,clientY:y,deltaY,cancelable:true})
 await wheel(-110)
 await expect.poll(async()=> (await first.boundingBox()).width).toBeGreaterThan(start.width)
 const after=await first.boundingBox()
 expect(after.width/start.width).toBeGreaterThan(1.45)
 expect(Math.abs((x-start.x)/start.width-(x-after.x)/after.width)).toBeLessThan(.01)
 expect(Math.abs((y-start.y)/start.height-(y-after.y)/after.height)).toBeLessThan(.01)
 await wheel(110)
 await expect.poll(async()=> (await first.boundingBox()).width).toBeLessThan(after.width)
 await page.getByRole('button',{name:'Fit width'}).click()
 await frame.click({position:{x:60,y:60}})
 await page.keyboard.press('Control+=')
 await expect.poll(async()=> (await first.boundingBox()).width).toBeGreaterThan(start.width*1.35)
 await page.keyboard.press('-')
 await expect.poll(async()=> (await first.boundingBox()).width).toBeCloseTo(start.width,0)
 await page.keyboard.press('+')
 await page.keyboard.press('Control+0')
 await expect(page.getByRole('button',{name:'Fit width'})).toHaveAttribute('aria-pressed','true')
 await page.getByLabel('Next page').click()
 await expect(page.getByLabel('PDF page 2',{exact:true})).toBeVisible()
 await page.getByLabel('Previous page').click()
 const number=page.getByLabel('Page number')
 const end=file?'23':'3'
 await number.fill(end)
 await number.press('Enter')
 await expect(page.getByLabel('PDF page '+end,{exact:true})).toBeVisible()
 canvas=page.getByLabel('PDF page '+end,{exact:true})
 const w=(await canvas.boundingBox()).width
 await page.getByLabel('Zoom in').click()
 await expect.poll(async()=> (await canvas.boundingBox())?.width||0).toBeGreaterThan(w)
 await page.getByLabel('Zoom out').click()
 await page.getByRole('button',{name:'Fit width'}).click()
 await expect(canvas).toBeVisible()
 await page.locator('.viewer').screenshot({path:'test-results/preview.png'})
 const ink=await canvas.evaluate(el=>{
   const bytes=el.getContext('2d').getImageData(0,0,el.width,el.height).data
   let count=0
   for(let i=0;i<bytes.length;i+=4)if(bytes[i]<200 && bytes[i+3]>0)count++
   return count
 })
 expect(ink).toBeGreaterThan(file?1000:3)
 await page.reload()
 canvas=first
 await expect(canvas).toBeVisible()
 await page.setViewportSize({width:375,height:760})
 await expect.poll(async()=> (await canvas.boundingBox())?.width||999).toBeLessThan(330)
 await input.setInputFiles('public/reading-room.pdf')
 await expect(page.getByText('of 1',{exact:true})).toBeVisible()
 await expect(canvas).toBeVisible()
 await page.locator('.viewer').screenshot({path:'test-results/small.png'})
 page.on('dialog',d=>d.accept())
 await page.getByText('Remove',{exact:true}).click()
 await expect(page.locator('canvas')).toHaveCount(0)
})

test('search modes and page links', async ({page})=>{
 test.setTimeout(120000)
 const file=process.env.VIEWER_TEST_FILE
 await page.goto('/')
 await page.locator('input[type=file]').setInputFiles(file||'public/reading-room.pdf')
 const field=page.getByRole('searchbox')
 const hit=page.locator('.hit').first()
 await field.fill(file?'chess':'reading')
 await field.press('Enter')
 await expect(hit).toBeVisible()
 if(file)await expect(page.locator('.summary')).toContainText('178 matches')
 await hit.click()
 await expect(page.getByLabel('Page number')).toHaveValue(file?'7':'1')
 await expect(page.getByLabel(file?'PDF page 7':'PDF page 1',{exact:true})).toBeVisible()
 const mark=page.locator('.evidence span').first()
 await expect(mark).toBeInViewport()
 const before=await mark.boundingBox()
 await page.getByLabel('Zoom in').click()
 await expect.poll(async()=> (await mark.boundingBox())?.width||0).toBeGreaterThan(before.width*1.3)
 await page.getByRole('button',{name:'Fit width'}).click()
 await hit.click()
 await expect(mark).toBeInViewport()
 await page.locator('.desk').screenshot({path:'test-results/search.png'})
 await field.fill('xyzunknownword')
 await expect(mark).toHaveCount(0)
 await field.press('Enter')
 await expect(page.locator('.summary')).toContainText('No matches')
 for(const mode of ['Semantic','Hybrid']){
   await page.getByRole('button',{name:mode,exact:true}).click()
   await field.fill(file?'How can the king be safe?':'When does the library open?')
   await field.press('Enter')
   await expect(hit).toBeVisible({timeout:90000})
   if(file){
     const hits=page.locator('.hit')
     await expect(hits).toHaveCount(10)
     const initial=await hit.textContent()
     const more=page.getByRole('button',{name:'Show more'})
     for(const count of [20,30,40]){
       await more.click()
       await expect(hits).toHaveCount(count)
       expect(await hit.textContent()).toBe(initial)
     }
     if(mode==='Hybrid')await expect(page.getByText(/Top 30 reranked/)).toBeVisible()
   }
   const number=(await hit.locator('strong').innerText()).match(/[0-9]+/)[0]
   await hit.click()
   await expect(page.getByLabel('Page number')).toHaveValue(number)
   await expect(mark).toBeInViewport()
   await expect(page.getByLabel('PDF page '+number,{exact:true})).toBeVisible()
   await page.locator('.sheet-view').screenshot({path:'test-results/'+mode+'.png'})
 }
 await page.getByLabel('Rerank results').uncheck()
 await expect(hit).toHaveCount(0)
 await field.press('Enter')
 await expect(hit).toBeVisible()
 await page.locator('input[type=file]').setInputFiles('public/reading-room.pdf')
 await expect(page.getByText('reading-room.pdf',{exact:true})).toBeVisible()
 await expect(hit).toHaveCount(0)
})

test('full document navigation',async({page})=>{
 test.setTimeout(90000)
 await page.goto('/')
 const file=process.env.VIEWER_TEST_FILE
 const input=page.locator('input[type=file]')
 if(file)await input.setInputFiles(file)
 else{
  const buffer=execFileSync('../backend/.venv/Scripts/python.exe',['-c',"import pymupdf,sys;d=pymupdf.open();[d.new_page().insert_text((72,72),'chess') for i in range(306)];sys.stdout.buffer.write(d.tobytes())"])
  await input.setInputFiles({name:'full.pdf',mimeType:'application/pdf',buffer})
 }
 const field=page.getByRole('searchbox')
 await field.fill('chess')
 await field.press('Enter')
 await expect(page.locator('.hit')).toHaveCount(100)
 const range=page.getByLabel('Match range')
 await range.selectOption(file?'100':'300')
 await expect(page.locator('.hit')).toHaveCount(file?78:6)
 await page.locator('.hit').last().click()
 const n=page.getByLabel('Page number')
 await expect(n).toHaveValue(file?'296':'306')
 await n.fill('306')
 await n.press('Enter')
 await expect(page.getByLabel('PDF page 306',{exact:true})).toBeVisible({timeout:15000})
 await expect(n).toHaveValue('306')
 await page.getByRole('button',{name:'Previous',exact:true}).click()
 await expect(page.locator('.hit')).toHaveCount(100)
 await page.getByRole('button',{name:'Next',exact:true}).click()
 await expect(page.locator('.hit')).toHaveCount(file?78:6)
})

test('chat sources and session history',async ({page})=>{
 test.setTimeout(120000)
 await page.goto('/')
 await page.getByText('Try a sample',{exact:false}).click()
 await page.getByRole('button',{name:'Chat',exact:true}).click()
 const question=page.getByLabel('Question',{exact:true})
 if(!process.env.LIVE_CHAT){
   await page.route('**/api/chat',route=>route.fulfill({json:{
     generation:1,answer:'The room opens on 12 September.',
     citations:[{id:'example',page:1,snippet:'The community reading room opens on 12 September.'}]
   }}))
   await page.route('**/api/citations/example',route=>route.fulfill({json:{
     generation:1,page:1,width:595,height:842,rotation:0,words:[{x0:60,y0:200,x1:400,y1:220}]
   }}))
 }
 await question.fill('When does the community reading room open?')
 await question.press('Enter')
 await expect(page.locator('.answer, .chat [role=alert]')).toBeVisible({timeout:95000})
 await expect(page.locator('.answer')).toContainText(/September/i)
 await page.locator('.sources button').first().click()
 await expect(page.locator('.chat blockquote')).toContainText(/September/i)
 await expect(page.locator('.evidence span').first()).toBeInViewport()
 await page.locator('.desk').screenshot({path:'test-results/chat.png'})
 await page.locator('.tool-switch').getByText('Search').click()
 await expect(page.getByRole('searchbox')).toBeVisible()
 await page.locator('.tool-switch').getByText('Chat').click()
 await expect(page.locator('.answer')).toBeVisible()
 await page.setViewportSize({width:375,height:760})
 await page.locator('.tools-panel').screenshot({path:'test-results/mobile-chat.png'})
 if(!process.env.LIVE_CHAT){
   const toggle=page.getByRole('checkbox',{name:/Use previous source/})
   await expect(toggle).toBeChecked()
   for(const enabled of [true,false]){
     if(!enabled) await toggle.uncheck()
     const sent=page.waitForRequest('**/api/chat')
     await question.fill('When does it open?')
     await question.press('Enter')
     expect((await sent).postDataJSON().previous_citation).toBe(enabled?'example':undefined)
     await expect(page.locator('.answer')).toHaveCount(enabled?2:3)
   }
   await page.getByText('Clear chat',{exact:true}).click()
   await expect(toggle).toHaveCount(0)
   await question.fill('When does the room open?')
   await question.press('Enter')
   await expect(page.locator('.answer')).toHaveCount(1)
 }
 await page.locator('input[type=file]').setInputFiles('public/reading-room.pdf')
 await expect(page.getByText('reading-room.pdf',{exact:true})).toBeVisible()
 await page.locator('.tool-switch').getByText('Chat').click()
 await expect(page.locator('.answer')).toHaveCount(0)
 await expect(page.locator('.evidence')).toHaveCount(0)
})
test('scan details leave the viewer in place',async ({page})=>{
 const buffer=execFileSync('../backend/.venv/Scripts/python.exe',['-c',"import pymupdf,sys; d=pymupdf.open(); p=d.new_page(); p.insert_text((72,100),'The library is open today.',fontsize=24); pix=p.get_pixmap(); p=d.new_page(); p.insert_image(p.rect,pixmap=pix); sys.stdout.buffer.write(d.tobytes(deflate=True))"])
 await page.goto('/')
 let release
 const gate=new Promise(resolve=>{release=resolve})
 await page.route('**/api/documents/upload',async route=>{await gate;await route.continue()})
 await page.locator('input[type=file]').setInputFiles({name:'scan.pdf',mimeType:'application/pdf',buffer})
 try{await expect(page.locator('.reading .scan-lens')).toBeVisible()}finally{release()}
 const info=page.getByRole('button',{name:'Scan details'})
 await expect(info).toBeVisible({timeout:15000})
 const viewer=page.locator('.sheet-view')
 await expect(viewer).toBeVisible()
 const top=await viewer.evaluate(el=>el.offsetTop)
 await info.click()
 await expect(page.locator('#scan-report')).toContainText('pages 2')
 expect(await viewer.evaluate(el=>el.offsetTop)).toBe(top)
 await page.keyboard.press('Escape')
 await expect(page.locator('#scan-report')).toBeHidden()
})
test('unverified chat shows separately linked text',async ({page})=>{
 await page.goto('/')
 await page.getByText('Try a sample',{exact:false}).click()
 await page.getByRole('button',{name:'Chat',exact:true}).click()
 await page.route('**/api/chat',route=>route.fulfill({json:{
   generation:1,answer:'No verified answer.',citations:[],
   related:[{id:'related',page:1,snippet:'The community reading room opens on 12 September.'}]
 }}))
 await page.route('**/api/citations/related',route=>route.fulfill({json:{
   generation:1,page:1,width:595,height:842,rotation:0,words:[{x0:60,y0:200,x1:400,y1:220}]
 }}))
 const field=page.getByLabel('Question',{exact:true})
 await field.fill('Should I visit?')
 await field.press('Enter')
 await expect(page.getByLabel('Related passages')).toContainText('September')
 await page.getByRole('button',{name:'View page 1'}).click()
 await expect(page.locator('.evidence span').first()).toBeInViewport()
 await expect(page.locator('.sources button')).toHaveCount(0)
})

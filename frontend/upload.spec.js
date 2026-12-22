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
 const choose=async(name,data=buffer)=>page.locator('input').setInputFiles({name,mimeType:'application/pdf',buffer:data})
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

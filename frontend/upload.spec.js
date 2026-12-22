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


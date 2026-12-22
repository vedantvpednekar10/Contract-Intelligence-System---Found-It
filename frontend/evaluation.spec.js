import {test,expect} from '@playwright/test'
import {execFileSync} from 'node:child_process'
import {readFileSync,writeFileSync} from 'node:fs'
test.use({channel:'chrome',baseURL:'http://127.0.0.1:5173'})
test('compare highlight rectangles to generated PDF layout', async({page})=>{
 test.setTimeout(180000)
 const docs=JSON.parse(readFileSync('../backend/evaluation/gold.json'))
 const results=[]
 await page.goto('/')
 for(const [i,j] of [[0,8],[4,1],[5,3],[6,2],[7,2]]){
  const buffer=execFileSync('../backend/.venv/Scripts/python.exe',['-c','import sys;sys.path.insert(0,"../backend/evaluation");from fixtures import build;sys.stdout.buffer.write(build('+i+')[1])'],{maxBuffer:20000000})
  const name='layout'+i+'.pdf'
  await page.locator('input[type=file]').setInputFiles({name,mimeType:'application/pdf',buffer})
  await expect(page.getByText(name,{exact:true})).toBeVisible()
  const gold=docs[i].pages[j]
  const field=page.getByRole('searchbox')
  await field.fill(gold.text)
  await field.press('Enter')
  if(gold.scan){
    await expect(page.getByText('No matches found.')).toBeVisible()
    results.push({i,j,scan:true,missing:true})
    continue
  }
  await page.locator('.hit').first().click()
  const overlay=page.locator('.evidence')
  await expect(overlay.locator('span')).toHaveCount(gold.boxes.length)
  await expect(page.getByLabel('PDF page '+(j+1),{exact:true})).toBeVisible()
  for(const zoom of ['fit','Zoom in','Zoom in']){
   if(zoom!=='fit'){
    const old=await page.locator('output').innerText()
    await page.getByLabel(zoom).click()
    await expect(page.locator('output')).not.toHaveText(old)
   }
   await expect(page.locator('.pdf-leaf:has(.evidence) canvas')).toBeVisible()
   const measured=await overlay.evaluate(el=>{
    const c=el.parentElement.querySelector('canvas').getBoundingClientRect()
    return Array.from(el.children,m=>{
      const b=m.getBoundingClientRect()
      return [(b.left-c.left)/c.width,(b.top-c.top)/c.height,(b.right-c.left)/c.width,(b.bottom-c.top)/c.height]
    })
   })
   const ious=measured.map(([a,b,c,d],k)=>{
     const [,l,t,r,h]=gold.boxes[k]
     const [x,y,u,v]=gold.rotation===90?[1-h/780,l/600,1-t/780,r/600]:[l/600,t/780,r/600,h/780]
     const area=Math.max(0,Math.min(c,u)-Math.max(a,x))*Math.max(0,Math.min(d,v)-Math.max(b,y))
     return area/((c-a)*(d-b)+(u-x)*(v-y)-area)
   })
   results.push({i,j,zoom:await page.locator('output').innerText(),ious})
  }
 }
 writeFileSync('../backend/evaluation/browser.json',JSON.stringify(results))
})


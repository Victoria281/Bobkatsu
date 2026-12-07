import {test,expect} from '@playwright/test';

test('buyer care groups photos and reports, saves checked notes, and separates finding from attendance',async({page})=>{
 await page.goto('/e2e/legacy-admin.html');await page.getByLabel('Admin password').fill('demo-admin');await page.getByRole('button',{name:'Sign in',exact:true}).click();await expect(page.getByRole('heading',{name:'Dashboard',exact:true})).toBeVisible();
 const session=await (await page.request.get('/api/auth/session')).json(),headers={'X-CSRF-Token':session.csrf};
 let db=(await (await page.request.get('/api/data')).json()).tables;
 const report=await (await page.request.post('/api/missing-inbox',{headers,data:{buyer_id:'101',username:'qye1dhds',description:'Care fixture blue badge',reference:'#CF23',quantity:1,image_ids:[db.Images[0].id]}})).json();
 await page.request.post('/api/missing-inbox',{headers,data:{buyer_id:'101',username:'qye1dhds',description:'Care fixture missing photocard',quantity:1}});
 await page.request.post('/api/buyer-followups',{headers,data:{buyer_id:'102',kind:'refund',description:'Care fixture refund',item_ids:[],reference:'',whole_order:false,amount:5,notes:''}});
 await page.reload();await page.locator('aside').getByRole('button',{name:'Follow up',exact:true}).click();
 await page.getByRole('textbox',{name:'Search follow-ups',exact:true}).fill('Care fixture');
 await expect(page.locator('.care-buyer-card')).toHaveCount(2);
 const buyer=page.locator('.care-buyer-card[data-buyer-id="101"]');await expect(buyer.locator('article')).toHaveCount(2);
 await expect(buyer.getByText('No photo attached',{exact:true})).toBeVisible();await buyer.getByRole('button',{name:'Open report photo',exact:true}).scrollIntoViewIfNeeded();await expect(buyer.getByRole('button',{name:'Open report photo',exact:true})).toBeEnabled();
 const item=buyer.locator('article').filter({hasText:'Care fixture blue badge'});
 await item.getByRole('checkbox',{name:'Checked · add to buyer notes',exact:true}).check();await expect(item.getByRole('status')).toContainText('Saved');
 await item.getByRole('checkbox',{name:'Find for next MMU',exact:true}).check();await expect(item.getByRole('status')).toContainText('Saved');
 await item.getByRole('combobox',{name:'Buyer at next MMU',exact:true}).selectOption('no');await expect(item.getByRole('status')).toContainText('Saved');
 await page.getByRole('button',{name:'Find next MMU',exact:true}).click();await expect(page.locator('.care-buyer-card')).toHaveCount(1);await expect(item).toBeVisible();
 await item.getByRole('button',{name:'Cannot find',exact:true}).click();await expect(item.getByRole('status')).toContainText('Saved');
 db=(await (await page.request.get('/api/data')).json()).tables;
 const saved=db.Discrepancies.find((r:any)=>r.id===report.report.id);expect(saved.status).toBe('open');expect(saved.find_next_mmu).toBe(true);expect(saved.next_mmu_choice).toBe('no');expect(saved.search_status).toBe('cannot_find');expect(db.Buyers.find((b:any)=>b.id==='101').notes).toContain('Cannot find.');
 await page.screenshot({path:'data/care-workspace-desktop.png',fullPage:true});await page.setViewportSize({width:390,height:844});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await page.screenshot({path:'data/care-workspace-mobile.png',fullPage:true});
 expect(await page.evaluate(()=>getComputedStyle(document.body).fontFamily)).toContain('Albert Sans');
});

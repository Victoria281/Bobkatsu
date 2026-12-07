import {test,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

test('topic evidence stays staged until approval and publishes only staff-safe fields',async({page})=>{
 await page.goto('/e2e/legacy-admin.html');await page.getByLabel('Admin password').fill('demo-admin');await page.getByRole('button',{name:'Sign in',exact:true}).click();await expect(page.getByRole('heading',{name:'Dashboard',exact:true})).toBeVisible();
 const session=await (await page.request.get('/api/auth/session')).json(),headers={'X-CSRF-Token':session.csrf};
 const body={source:'telegram_topic',source_key:'fixture-topic-2',submission_id:'fixture-album-1',username:'fixture_buyer',kind:'Missing item',description:'PRIVATE buyer evidence and payment amount',report_name:'',association_uncertain:true,evidence:{chat_id:-1006026396650,topic_id:2,message_ids:[3,4],review_reason:'Review hidden forward origin'},image_ids:[]};
 const staged=await (await page.request.post('/api/tracker/intake/stage',{headers,data:body})).json();
 const duplicate=await (await page.request.post('/api/tracker/intake/stage',{headers,data:body})).json();expect(duplicate.id).toBe(staged.id);
 let db=(await (await page.request.get('/api/data')).json()).tables;expect(db.Discrepancies.filter((r:any)=>r.intake_id===staged.id)).toHaveLength(0);
 await page.reload();await page.locator('aside').getByRole('button',{name:'Buyer submissions',exact:true}).click();
 const intake=page.locator('.intake-card').filter({hasText:'fixture_buyer'});await intake.locator('summary').first().click();await expect(intake).toContainText('PRIVATE buyer evidence');
 await intake.getByRole('button',{name:'Checked · add to buyer notes',exact:true}).click();
 await expect(intake).toHaveCount(0);
 const row=page.locator('.care-buyer-card').filter({hasText:'fixture_buyer'});await expect(row).toContainText('Not imported');await expect(row).toContainText('Checked · in buyer notes');
 await row.getByText('Publish to tracker',{exact:true}).click();await row.getByLabel('Public report label',{exact:true}).fill('Missing fixture badge');await row.getByRole('combobox',{name:'Public status',exact:true}).selectOption('Will be finding');await row.getByLabel('Buyer-safe handling note',{exact:true}).fill('Checking with supplier');await row.getByRole('button',{name:'Publish label',exact:true}).click();
 await expect(row).toContainText('Published');
 db=(await (await page.request.get('/api/data')).json()).tables;const report=db.Discrepancies.find((r:any)=>r.intake_id===staged.id);expect(report.tracker_title).toBe('Missing fixture badge');expect(report.description).toBe(body.description);expect(report.original_evidence.message_ids).toEqual([3,4]);
 await page.setViewportSize({width:390,height:844});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});

test('Apps Script form sends public name and optional photo while lookup displays only safe fields',async({page})=>{
 await page.addInitScript(()=>{
  (window as any).mockSubmissions=[];
  const runner:any={success:()=>{},failure:()=>{},withSuccessHandler(fn:any){this.success=fn;return this},withFailureHandler(fn:any){this.failure=fn;return this},lookupReports(){this.success([{type:'Missing item',title:'Safe fixture name',status:'Awaiting review',date:'2026-12-01',description:'PRIVATE DESCRIPTION',drive_link:'https://drive.google.com/SECRET'}])},submitBuyerReport(input:any){(window as any).mockSubmissions.push(input);this.success({received:true})}};
  (window as any).google={script:{run:runner}};
 });
 await page.route('**/apps-script-fixture',route=>route.fulfill({contentType:'text/html',body:readFileSync('deploy/buyer-tracker-apps-script/Index.html','utf8')}));
 await page.goto('/apps-script-fixture');await page.getByRole('button',{name:'Send a report',exact:true}).click();
 const form=page.locator('#report');await form.getByLabel('Telegram username',{exact:true}).fill('fixture_buyer');await form.getByLabel('Public-safe report name',{exact:true}).fill('Safe fixture name');await form.getByLabel('Private description',{exact:true}).fill('PRIVATE DESCRIPTION');
 await form.locator('input[type=file]').setInputFiles({name:'photo.png',mimeType:'image/png',buffer:Buffer.from([137,80,78,71,13,10,26,10])});
 await form.getByRole('button',{name:'Send report',exact:true}).click();await expect(page.locator('#reportStatus')).toContainText('Report received');
 const sent=await page.evaluate(()=>(window as any).mockSubmissions[0]);expect(sent.reportName).toBe('Safe fixture name');expect(sent.photo.mime).toBe('image/png');expect(sent.photo.data).toBeTruthy();
 await page.getByRole('button',{name:'Find my reports',exact:true}).click();await page.locator('#lookup').getByLabel('Telegram username',{exact:true}).fill('fixture_buyer');await page.getByRole('button',{name:'Search reports',exact:true}).click();
 await expect(page.locator('#results')).toContainText('Safe fixture name');await expect(page.locator('#results')).not.toContainText('PRIVATE');await expect(page.locator('#results a')).toHaveCount(0);
});

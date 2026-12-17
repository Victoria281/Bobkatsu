import {expect,test} from '@playwright/test';

test('a packed hashtag can be marked done without sending to Telegram',async({page})=>{
 await page.goto('/');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 await page.getByRole('button',{name:/Alyssa Tan/}).click();
 await page.getByRole('button',{name:'Add hashtag',exact:true}).click();
 await page.getByRole('dialog').getByLabel('Hashtag',{exact:true}).fill('#DONE BUTTON TEST');
 await page.getByRole('dialog').getByRole('button',{name:'Save',exact:true}).click();
 await page.getByRole('checkbox',{name:/DONE BUTTON TEST/}).check();
 await page.getByRole('button',{name:'Load 1 order'}).click();
 const order=page.locator('.pw-loaded').filter({has:page.getByRole('heading',{name:'#DONE BUTTON TEST',exact:true})});
 await order.getByRole('button',{name:'Add items',exact:true}).click();
 await order.getByLabel('Item name',{exact:true}).fill('Done test badge');
 await order.getByRole('button',{name:'Add to draft',exact:true}).click();
 await page.getByRole('button',{name:'Save to Google Sheets',exact:true}).click();
 await expect(page.locator('.pw-notice')).toContainText('Saved to Google Sheets');
 const pack=order.getByRole('button',{name:'Pack all pending'});
 for(let index=0;index<await pack.count();index++){
  if(await pack.nth(index).isEnabled())await pack.nth(index).click();
 }
 let sent=false;
 page.on('request',request=>{if(request.method()==='POST'&&new URL(request.url()).pathname==='/api/packing-workspace/telegram')sent=true});
 await order.getByRole('button',{name:'Mark as done',exact:true}).click();
 await expect(page.locator('.pw-notice')).toContainText('#DONE BUTTON TEST moved to Done.');
 const done=page.locator('.pw-done');
 await done.locator('summary').click();
 await expect(done.getByRole('checkbox',{name:/DONE BUTTON TEST/})).toBeVisible();
 await page.reload();
 await page.locator('.pw-done summary').click();
 await expect(page.locator('.pw-done').getByRole('checkbox',{name:/DONE BUTTON TEST/})).toBeVisible();
 expect(sent).toBe(false);
});

test('mobile workspace loads scoped lists and selected items and saves a packing draft',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 const requests:string[]=[];
 page.on('request',request=>{
  const url=new URL(request.url());
  if(url.pathname.startsWith('/api/'))requests.push(url.pathname);
 });
 await page.goto('/');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 const sections=page.getByRole('navigation',{name:'Workspace sections'});
 await expect(sections.getByRole('button')).toHaveText(['MMU','Buyers','Hashtags','Missing items','Refunds','Hashtag refunds','Billing sync']);
 await expect(page.getByText('Alyssa Tan',{exact:true})).toBeVisible();
 expect(requests).not.toContain('/api/data');
 expect(requests).not.toContain('/api/packing-workspace/buyers/101');
 await sections.getByRole('button',{name:'Hashtags'}).click();
 await page.getByRole('textbox',{name:'Search orders or hashtags'}).fill('thaibookfair');
 await page.getByRole('button',{name:'#thaibookfair',exact:true}).click();
 await page.getByRole('button',{name:/Alyssa Tan/}).click();
 await expect(page.getByRole('heading',{name:'Alyssa Tan'})).toBeVisible();
 await expect(page.getByRole('textbox',{name:'Search buyer hashtags'})).toHaveValue('#thaibookfair');
 const order=page.getByRole('checkbox',{name:/thaibookfair/i});
 await expect(order).toBeVisible();
 expect(requests).not.toContain('/api/packing-workspace/buyers/101/items');
 await order.check();
 await page.getByRole('button',{name:'Load 1 order'}).click();
 await page.getByRole('button',{name:'Add Packed unit to Acrylic stand'}).click();
 await page.getByRole('button',{name:'Save locally'}).click();
 await expect(page.locator('.pw-notice')).toContainText('Draft saved on this device');
 await page.getByRole('button',{name:'Form packing message'}).click();
 await expect(page.getByRole('textbox',{name:'Message',exact:true})).toHaveValue(/#thaibookfair/);
 await page.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(page.locator('.pw-notice')).toContainText('Saved to Google Sheets');
 await expect(page.getByLabel('Packed quantity for Acrylic stand')).toHaveText('1');
 await expect(page.getByRole('button',{name:'Send to Telegram channel'})).toBeDisabled();
 expect(requests).not.toContain('/api/data');
 expect(requests.some(path=>path.startsWith('/api/media/'))).toBe(false);
 expect(await page.locator('body').evaluate(el=>el.scrollWidth)).toBeLessThanOrEqual(390);
});


test('old admin bookmarks open the packing workspace',async({page})=>{
 await page.goto('/admin');
 await expect(page).toHaveURL(/\/$/);
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 await expect(page.getByRole('navigation',{name:'Workspace sections'}).getByRole('button',{name:'Buyers'})).toBeVisible();
 await expect(page.getByRole('heading',{name:'Dashboard',exact:true})).toHaveCount(0);
});

test('staff can queue buyers, edit a shared hashtag, and track a converted refund',async({page,context})=>{
 await context.grantPermissions(['clipboard-read','clipboard-write']);
 await page.goto('/');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 await page.getByRole('navigation',{name:'Workspace sections'}).getByRole('button',{name:'MMU',exact:true}).click();
 const queue=page.getByRole('region',{name:'Saturday MMU queue'});
 await queue.getByRole('button',{name:'Add usernames'}).click();
 await page.getByLabel('Paste usernames').fill('Missing items ppl\n@vinvinclub\nNew ppl\n@qye1dhds');
 await page.getByRole('button',{name:'Add to MMU'}).click();
 await expect(queue.locator('.pw-mmu-buyer')).toHaveCount(2);
 await expect(queue.locator('.pw-mmu-buyer').first()).toContainText('@vinvinclub');
 await queue.getByRole('button',{name:'Copy list'}).click();
 await expect.poll(()=>page.evaluate(()=>navigator.clipboard.readText())).toBe('@vinvinclub\n@qye1dhds');
 const alyssa=queue.locator('.pw-mmu-buyer').filter({hasText:'Alyssa Tan'});
 await alyssa.locator('summary').click();
 await alyssa.getByRole('button',{name:'Enter buyer'}).click();
 await expect(page.getByLabel('Packing status',{exact:true})).toHaveValue('not_started');
 await page.getByLabel('Packing status',{exact:true}).selectOption('find_vinny');
 await expect(page.getByRole('status')).toHaveCount(0);
 await expect(page.getByLabel('Packing status',{exact:true})).toHaveValue('find_vinny');
 await page.getByRole('button',{name:'Add hashtag'}).click();
 await page.getByRole('dialog').getByLabel('Hashtag',{exact:true}).fill('#TEST PACK');
 await page.getByRole('dialog').getByRole('button',{name:'Save',exact:true}).click();
 await page.getByRole('checkbox',{name:/TEST PACK/}).check();
 await page.getByRole('button',{name:'Load 1 order'}).click();
 await page.getByRole('button',{name:'Edit hashtag & link'}).click();
 await page.getByRole('dialog').getByLabel('Hashtag',{exact:true}).fill('#TEST PACK 2');
 await page.getByLabel('Apply changes to').selectOption('order');
 await page.getByLabel('Spreadsheet link').fill('https://docs.google.com/spreadsheets/d/test-sheet/edit');
 await page.getByRole('dialog').getByRole('button',{name:'Save',exact:true}).click();
 await expect(page.getByRole('link',{name:'Open spreadsheet'})).toHaveAttribute('href','https://docs.google.com/spreadsheets/d/test-sheet/edit');
 await page.getByRole('button',{name:'Start refund tracking'}).click();
 await page.getByLabel('Item name',{exact:true}).fill('Old badge');
 await page.getByLabel('Currency',{exact:true}).fill('USD');
 await page.getByLabel('Total refund cost',{exact:true}).fill('10');
 await page.getByLabel('SGD per 1 USD').fill('1.33');
 await page.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(page.getByRole('region',{name:'Buyer refunds'}).getByRole('status')).toHaveText('Saved to Google Sheets');
 await page.getByRole('navigation',{name:'Workspace sections'}).getByRole('button',{name:'Refunds',exact:true}).click();
 await page.getByText('Other refunds',{exact:true}).click();
 await page.locator('.pw-refund-row summary').filter({hasText:'Alyssa Tan'}).click();
 await expect(page.getByText('Old badge',{exact:true})).toBeVisible();
 await expect(page.getByText(/13\.30/).last()).toBeVisible();
 await page.locator('.pw-refund-items article').filter({hasText:'Old badge'}).locator('summary').click();
 await page.getByRole('button',{name:'Move to missing items',exact:true}).click();
 await expect(page.getByText('Old badge',{exact:true})).toHaveCount(0);
 await page.getByRole('navigation',{name:'Workspace sections'}).getByRole('button',{name:'Hashtags',exact:true}).click();
 await page.getByRole('textbox',{name:'Search orders or hashtags'}).fill('test pack 2');
 await page.getByRole('button',{name:'#TEST PACK 2',exact:true}).click();
 await expect(page.getByRole('region',{name:'Buyers under #TEST PACK 2'}).getByRole('button',{name:/Alyssa Tan/})).toBeVisible();
});

test('buyer refunds preserve a local draft and retry a Sheets save without duplicate lines',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 const reads:string[]=[];
 page.on('request',request=>{
  const url=new URL(request.url());
  if(request.method()==='GET'&&url.pathname.endsWith('/refunds'))reads.push(url.pathname);
 });
 await page.goto('/');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 const buyerNavigation=page.getByRole('navigation',{name:'Buyer sections'});
 const refunds=page.getByRole('region',{name:'Buyer refunds'});
 const openBuyer=async(name:string)=>{
  await page.getByRole('region',{name:'Buyers',exact:true}).getByRole('button',{name:new RegExp(name)}).and(page.locator('button:enabled')).click();
  await expect(page.getByRole('heading',{name})).toBeVisible();
  await buyerNavigation.getByRole('button',{name:'Refunds',exact:true}).click();
 };
 await page.getByRole('button',{name:/Sarah Lee/}).click();
 await expect(page.getByRole('heading',{name:'Sarah Lee'})).toBeVisible();
 expect(reads).toEqual([]);
 await buyerNavigation.getByRole('button',{name:'Refunds',exact:true}).click();
 await expect(refunds.getByText('No refund items',{exact:true})).toBeVisible();
 await refunds.getByRole('button',{name:'Add item'}).click();
 const manual=refunds.locator('fieldset').nth(0);
 await manual.getByLabel('Hashtag',{exact:true}).fill('#RETRO');
 await manual.getByLabel('Item name').fill('Vintage pin');
 await manual.getByLabel('Quantity').fill('2');
 await manual.getByLabel('Note').fill('Check the original order');
 await manual.getByLabel('Total refund cost').fill('17.50');

 await manual.getByLabel('Urgent').check();
 await refunds.getByRole('button',{name:'Add item'}).click();
 const linked=refunds.locator('fieldset').nth(1);
 await linked.getByText('Link purchased item',{exact:true}).click();
 await linked.getByRole('combobox',{name:'Order',exact:true}).selectOption('b1');
 await linked.getByRole('combobox',{name:'Purchased item',exact:true}).selectOption({label:'Acrylic stand · Earth · 15 cm'});
 await linked.getByLabel('Total refund cost').fill('5');
 await refunds.getByLabel('Workflow status for all refund items').selectOption('vinny_to_check');
 await refunds.getByRole('button',{name:'Save locally'}).click();
 await expect(refunds.getByRole('status')).toHaveText('Draft saved on this device');

 await page.reload();
 await expect(page.getByRole('heading',{name:'Sarah Lee'})).toBeVisible();
 await page.getByRole('button',{name:'Buyers',exact:true}).last().click();
 await openBuyer('Mika Wong');
 await expect(refunds.getByText('No refund items',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Buyers',exact:true}).last().click();
 await openBuyer('Sarah Lee');
 await expect(manual.getByLabel('Item name')).toHaveValue('Vintage pin');
 await expect(manual.getByLabel('Urgent')).toBeChecked();
 await expect(linked.getByLabel('Item name')).toHaveValue('Acrylic stand');

 let attempts=0;
 await page.route('**/api/packing-workspace/buyers/106/refunds',async route=>{
  if(route.request().method()!=='PUT')return route.continue();
  attempts++;
  if(attempts===1)return route.fulfill({status:502,json:{detail:'Test Sheets rejection'}});
  if(attempts===2){
   const committed=await route.fetch();
   expect(committed.ok()).toBeTruthy();
   return route.fulfill({status:502,json:{detail:'Test lost save response'}});
  }
  return route.continue();
 });
 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(refunds.getByRole('alert')).toHaveText('Test Sheets rejection');
 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(refunds.getByRole('alert')).toHaveText('Test lost save response');
 await page.reload();
 await expect(page.getByRole('heading',{name:'Sarah Lee'})).toBeVisible();
 await expect(refunds.locator('fieldset')).toHaveCount(2);
 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(refunds.getByRole('status')).toHaveText('Saved to Google Sheets');
 await expect(refunds.locator('fieldset')).toHaveCount(2);
 expect(await page.locator('body').evaluate(el=>el.scrollWidth)).toBeLessThanOrEqual(390);
 await manual.getByLabel('Total refund cost').fill('18.50');
 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(refunds.getByRole('status')).toHaveText('Saved to Google Sheets');

 await page.getByRole('navigation',{name:'Workspace sections'}).getByRole('button',{name:'Refunds',exact:true}).click();
 const urgent=page.getByRole('region',{name:'Urgent',exact:true});
 const summary=urgent.locator('.pw-refund-row summary').filter({hasText:'Sarah Lee'});
 await expect(summary).toContainText('1 item');
 await expect(summary).toContainText('18.50');
 await summary.click();
 await expect(urgent.getByText('Vintage pin',{exact:true})).toBeVisible();
 await expect(urgent.getByLabel('Refund status for Vintage pin')).toHaveValue('vinny_to_check');
 const review=page.getByRole('region',{name:'Vinny to check',exact:true});
 const reviewSummary=review.locator('.pw-refund-row summary').filter({hasText:'Sarah Lee'});
 await expect(reviewSummary).toContainText('5.00');
 await reviewSummary.click();
 await expect(review.getByText('Acrylic stand',{exact:true})).toBeVisible();
 page.once('dialog',dialog=>dialog.accept());
 await review.getByLabel('Refund status for Acrylic stand').selectOption('done');
 await expect(review.getByLabel('Refund status for Acrylic stand')).toHaveCount(0);

 await page.getByRole('navigation',{name:'Workspace sections'}).getByRole('button',{name:'Buyers',exact:true}).click();
 await expect(page.getByRole('region',{name:'Buyers',exact:true}).locator('[aria-busy]')).toHaveAttribute('aria-busy','false');
 await openBuyer('Sarah Lee');
 await refunds.getByLabel('Workflow status for all refund items').selectOption('done');
 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 const completed=refunds.locator('details.pw-refund-done');
 await expect(completed.locator('summary').first()).toHaveText('Completed (2)');
 await expect(completed).toHaveJSProperty('open',false);

});

test('send loaded packing items to refunds and prioritize the shared queue',async({page})=>{
 await page.goto('/');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 await page.getByRole('button',{name:/Mika Wong/}).click();
 const buyerSections=page.getByRole('navigation',{name:'Buyer sections'});
 await buyerSections.getByRole('button',{name:'Refunds',exact:true}).click();
 const refunds=page.getByRole('region',{name:'Buyer refunds'});
 await expect(refunds.getByText('No refund items')).toBeVisible();
 await buyerSections.getByRole('button',{name:'Packing'}).click();
 await page.getByRole('checkbox',{name:/thaibookfair/i}).check();
 await page.getByRole('button',{name:'Load 1 order'}).click();
 const dialog=page.getByRole('dialog',{name:'Send for refund'});
 const send=async()=>{
  await page.getByRole('button',{name:'Send Acrylic stand for refund'}).click();
  await dialog.getByLabel('Refund quantity').fill('2');
  await dialog.getByRole('button',{name:'Send for refund'}).click();
 };
 await send();
 await expect(page.locator('.pw-notice')).toHaveText('Item added to Refunds.');
 await expect(page.getByText('Refund pending · 2',{exact:true})).toBeVisible();
 const stand=page.locator('.pw-item').filter({hasText:'Acrylic stand'});
 await expect(stand.getByText('1 pending',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Send Photocard set for refund'}).click();
 await dialog.getByLabel('Refund quantity').fill('2');
 await dialog.getByRole('button',{name:'Send for refund'}).click();
 await expect(page.locator('.pw-notice')).toHaveText('Item added to Refunds.');
 const cards=page.locator('.pw-item').filter({hasText:'Photocard set'});
 await expect(cards.getByText('No quantity left to pack')).toBeVisible();
 await expect(cards.getByRole('button',{name:/Add Packed unit/})).toHaveCount(0);
 await buyerSections.getByRole('button',{name:'Refunds',exact:true}).click();
 const acrylic=refunds.getByRole('group',{name:'Acrylic stand'});
 const photocard=refunds.getByRole('group',{name:'Photocard set'});
 await expect(acrylic.getByLabel('Quantity')).toHaveValue('2');
 await expect(acrylic.getByLabel('Total refund cost')).toHaveValue('24.00');
 await acrylic.locator('summary').click();
 await acrylic.getByLabel('Urgent').check();
 await refunds.getByLabel('Workflow status for all refund items').selectOption('vinny_to_check');
 await expect(refunds.getByLabel('Workflow status for all refund items')).toHaveValue('vinny_to_check');
 await photocard.getByLabel('Total refund cost').fill('12');
 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(refunds.getByRole('status')).toHaveText('Saved to Google Sheets');
 await page.getByRole('navigation',{name:'Workspace sections'}).getByRole('button',{name:'Refunds',exact:true}).click();
 const groups=page.locator('.pw-refund-group');
 await expect(groups).toHaveCount(3);
 await expect(groups.nth(0).locator('h3')).toHaveText('Urgent');
 await expect(groups.nth(1).locator('h3')).toHaveText('Vinny to check');
 await expect(groups.nth(2)).toHaveJSProperty('open',false);
 await groups.nth(0).locator('.pw-refund-row summary').filter({hasText:'Mika Wong'}).click();
 await expect(groups.nth(0).getByText('Acrylic stand',{exact:true})).toBeVisible();
 await expect(groups.nth(0).locator('summary').getByText('1 item · $24.00',{exact:true})).toBeVisible();
 await groups.nth(1).locator('.pw-refund-row summary').filter({hasText:'Mika Wong'}).click();
 await expect(groups.nth(1).getByText('Photocard set',{exact:true})).toBeVisible();
 const photoRequest=page.locator('.pw-refund-items article').filter({hasText:'Photocard set'});
 const photoStatus=photoRequest.getByLabel('Refund status for Photocard set');
 await photoStatus.selectOption('on_hold');
 await expect(photoStatus).toHaveValue('on_hold');
 await expect(photoRequest.getByRole('checkbox',{name:'Select Photocard set'})).toBeDisabled();
 await photoStatus.selectOption('passed');
 await expect(photoStatus).toHaveValue('passed');
 await expect(photoRequest.getByRole('checkbox',{name:'Select Photocard set'})).toBeEnabled();
 page.once('dialog',dialog=>dialog.accept());
 await photoRequest.getByRole('checkbox',{name:'Select Photocard set'}).check();
 await groups.nth(1).getByRole('button',{name:'Mark selected done (1)'}).click();
 await expect(photoRequest).toHaveCount(0);
 const standRequest=page.locator('.pw-refund-items article').filter({hasText:'Acrylic stand'});
 await standRequest.locator('summary').click();
 page.once('dialog',dialog=>dialog.accept());
 await standRequest.getByRole('button',{name:'Delete refund'}).click();
 await expect(standRequest).toHaveCount(0);

 await page.getByRole('navigation',{name:'Workspace sections'}).getByRole('button',{name:'Buyers'}).click();
 await page.getByRole('button',{name:/Mika Wong/}).click();
 await page.getByRole('checkbox',{name:/thaibookfair/i}).check();
 await page.getByRole('button',{name:'Load 1 order'}).click();
 await expect(stand.getByText('3 pending',{exact:true})).toBeVisible();
 await expect(stand.getByText(/Refund pending/)).toHaveCount(0);
 await expect(cards.getByText('No quantity left to pack')).toBeVisible();

});

test('manually added refunds can be deleted and a sent buyer stays in Saturday MMU',async({page})=>{
 await page.goto('/');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 await page.getByRole('button',{name:/Kai Chen/}).click();
 await page.getByRole('button',{name:'Start packing'}).click();
 await expect(page.getByLabel('Packing status')).toHaveValue('not_started');
 await page.getByRole('button',{name:'Start refund tracking'}).click();
 const refunds=page.getByRole('region',{name:'Buyer refunds'});
 await refunds.getByLabel('Item name').fill('Manual test line');
 await refunds.getByLabel('Total refund cost').fill('5');
 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(refunds.getByRole('status')).toHaveText('Saved to Google Sheets');
 await refunds.getByRole('group',{name:'Manual test line'}).locator('summary').click();
 page.once('dialog',dialog=>dialog.accept());
 await refunds.getByRole('button',{name:'Delete refund'}).click();
 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(refunds.getByRole('status')).toHaveText('Saved to Google Sheets');
 await expect(refunds.getByText('No refund items')).toBeVisible();

 const session=await (await page.request.get('/api/auth/session')).json();
 const result=await page.request.post('/api/packing-workspace/buyers/104/finish',{
  headers:{'X-CSRF-Token':session.csrf},data:{order_ids:[],message_id:9876,text:'Demo packing message'},
 });
 expect(result.ok()).toBe(true);
 await page.getByRole('navigation',{name:'Workspace sections'}).getByRole('button',{name:'MMU',exact:true}).click();
 await expect(page.getByRole('region',{name:'Saturday MMU queue'}).locator('summary').filter({hasText:'Kai Chen'})).toContainText('Packed');
});

test('hashtag refunds adds a missed order item and queues items for multiple buyers',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 await page.goto('/');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 const tabs=page.getByRole('navigation',{name:'Workspace sections'});
 await tabs.getByRole('button',{name:'Hashtag refunds',exact:true}).click();
 await page.getByLabel('Refund hashtag').fill('thaibookfair');
 await page.getByRole('button',{name:'Find buyers'}).click();
 const results=page.getByRole('region',{name:'Hashtag buyers'});
 await expect(results.getByRole('heading',{name:/#thaibookfair/})).toBeVisible();
 await results.getByRole('button',{name:'Add item for Alyssa Tan in Thai Book Fair'}).click();
 const dialog=page.getByRole('dialog',{name:'Add missing order item'});
 await dialog.getByLabel('Item name').fill('Unlisted charm');
 await dialog.getByLabel('Quantity',{exact:true}).fill('2');
 await dialog.getByLabel('Total cost (SGD)').fill('14');
 await dialog.getByRole('button',{name:'Save item'}).click();
 await results.getByRole('checkbox',{name:'Select Unlisted charm for Alyssa Tan'}).check();
 await results.getByRole('checkbox',{name:'Select Acrylic stand for Sarah Lee'}).check();
 await results.getByLabel('Refund quantity',{exact:true}).first().fill('2');
 await results.getByRole('button',{name:'Send selected for refund (2)'}).click();
 await expect(page.getByRole('status')).toHaveText('2 sent for refund.');
 await expect(results.getByRole('checkbox',{name:'Select Unlisted charm for Alyssa Tan'})).toBeDisabled();
 expect(await page.locator('body').evaluate(element=>element.scrollWidth)).toBeLessThanOrEqual(390);

 await tabs.getByRole('button',{name:'Refunds',exact:true}).click();
 await page.getByRole('region',{name:'Vinny to check',exact:true}).locator('.pw-refund-row summary').filter({hasText:'Alyssa Tan'}).click();
 await expect(page.getByText('Unlisted charm',{exact:true})).toBeVisible();
 await expect(page.locator('.pw-refund-items article').filter({hasText:'Unlisted charm'})).toContainText('$14.00');
});

test('billing sync resolves pasted usernames and reports skipped buyers',async({page})=>{
 await page.goto('/');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 const tabs=page.getByRole('navigation',{name:'Workspace sections'});
 await tabs.getByRole('button',{name:'Billing sync',exact:true}).click();
 const session=await (await page.request.get('/api/auth/session')).json();
 const response=await page.request.post('/api/imports',{
  headers:{'X-CSRF-Token':session.csrf},data:{buyer_ids:['101'],job_type:'historical'},
 });
 expect(response.ok()).toBe(true);
 const {id}=await response.json();
 await expect.poll(async()=>{
  const result=await page.request.get('/api/imports/'+id);
  return (await result.json()).job_status;
 }).toBe('completed');
 await page.getByLabel('Telegram usernames').fill('@QYE1DHDS, oldalyssa\nmissing_fixture\n@peachykai\n@newbuyer');
 await page.getByRole('button',{name:'Sync new billing messages'}).click();
 await expect(page.getByRole('status')).toHaveText('Billing sync completed · 3 buyers synced');
 await expect(page.locator('.pw-sync-cards article').filter({hasText:'@qye1dhds'})).toContainText('Done');
 await expect(page.getByText('@missing_fixture · No matching private Telegram chat',{exact:true})).toBeVisible();
 await expect(page.locator('.pw-sync-cards article').filter({hasText:'@peachykai'})).toContainText('Done');
 await expect(page.locator('.pw-sync-cards article').filter({hasText:'@newbuyer'})).toContainText('Done');
});

test('billing sync shows progress cards and submits hashtag and item edits together',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 const fixture={orders:[{id:'known',revision:1,name:'#CF23',hashtag:'#CF23',spreadsheet_url:''},
  {id:'unknown',revision:1,name:'Order',hashtag:'',spreadsheet_url:''}],
  bills:[{id:'order',revision:1,buyer_id:'101',order_id:'unknown',
   items:[{id:'item',revision:1,name:'Charm',quantity:1,cost:3,currency:'SGD'}]}]};
 let finish=false;
 const job=(done:boolean)=>({id:'batch',job_status:done?'completed':'running',current_buyer_id:'101',
  buyer_status:{'101':done?'completed':'queued'},completed_buyers:done?['101']:[]});
 await page.route('**/api/sync/usernames',route=>route.fulfill({json:{job:job(false),buyers:{'101':'buyer_one'},skipped:[]}}));
 await page.route('**/api/imports/batch',route=>route.fulfill({json:job(finish)}));
 await page.route('**/api/sync/billing-review/batch',async route=>{
  if(route.request().method()==='PUT'){
   const edits=route.request().postDataJSON().edits;
   expect(edits.map((edit:{action:string})=>edit.action)).toEqual(['hashtag','delete','item','assign']);
   expect(edits[3]).toMatchObject({hashtag:'#Created',create:true});
   await route.fulfill({json:{...fixture,bills:[]}});
  }else await route.fulfill({json:fixture});
 });
 await page.goto('/');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 await page.getByRole('button',{name:'Billing sync',exact:true}).click();
 await page.getByLabel('Telegram usernames').fill('@buyer_one');
 const start=page.getByRole('button',{name:'Sync new billing messages'});
 await start.click();
 const card=page.locator('.pw-sync-cards article');
 await expect(card).toContainText('Scraping…');
 await expect(start).toBeDisabled();
 finish=true;
 await expect(card).toContainText('Done');
 await expect(start).toBeEnabled();
 const review=page.getByRole('region',{name:'Billing review'});
 await review.getByRole('button',{name:'Edit #CF23'}).click();
 await review.getByLabel('Spreadsheet link').fill('https://docs.google.com/spreadsheets/d/example/edit');
 await review.getByRole('button',{name:'Delete item'}).click();
 await review.getByRole('button',{name:'Add item'}).click();
 await review.getByLabel('Item name').fill('Missed badge');
 await review.getByLabel('Total cost').fill('8.50');
 await review.getByRole('button',{name:'Create new'}).click();
 await review.getByLabel('New hashtag',{exact:true}).fill('#Created');
 await review.getByRole('button',{name:'Save review to Google Sheets'}).click();
 await expect(review.getByRole('status')).toHaveText('Review saved.');
 expect(await page.locator('body').evaluate(element=>element.scrollWidth)).toBeLessThanOrEqual(390);
});

test('reopen a done item or hashtag and show saved prices',async({page})=>{
 await page.goto('/');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 const buyer=page.getByRole('region',{name:'Buyers',exact:true}).getByRole('button',{name:/Kai Chen/});
 await expect(buyer).toBeVisible();
 const session=await (await page.request.get('/api/auth/session')).json();
 const headers={'X-CSRF-Token':session.csrf};
 const bill=await (await page.request.post('/api/bills',{headers,data:{bill_name:'Reopen fixture',hashtags:['#REOPEN']}})).json();
 const create=async(name:string)=>{
  const response=await page.request.post('/api/items',{headers,data:{
   buyer_id:'104',master_bill_id:bill.id,item_name:name,ordered_quantity:2,
  }});
  expect(response.ok(),await response.text()).toBe(true);
  return response.json();
 };
 const first=await create('First piece');
 const second=await create('Second piece');
 const review=await page.request.put('/api/packing-workspace/buyers/104',{headers,data:{changes:[
  {id:first.id,revision:first.revision,status:'packed'},{id:second.id,revision:second.revision,status:'packed'},
 ]}});
 expect(review.ok(),await review.text()).toBe(true);
 const finish=await page.request.post('/api/packing-workspace/buyers/104/finish',{headers,data:{
  order_ids:[bill.id],message_id:871672,text:'Demo packing delivery',
 }});
 expect(finish.ok()).toBe(true);
 await buyer.click();
 await page.locator('.pw-done summary').click();
 await page.getByRole('checkbox',{name:/REOPEN/}).check();
 await page.getByRole('button',{name:'Load 1 order'}).click();
 const a=page.locator('.pw-item').filter({hasText:'First piece'});
 const b=page.locator('.pw-item').filter({hasText:'Second piece'});
 await a.getByRole('button',{name:'Add price'}).click();
 const price=page.getByRole('dialog',{name:'Add item price'});
 await price.getByLabel('Total price (SGD)').fill('9.50');
 await price.getByRole('button',{name:'Save price'}).click();
 await expect(a.getByText(/Total .*9\.50.*4\.75 each/)).toBeVisible();
 page.once('dialog',dialog=>dialog.accept());
 await a.getByRole('button',{name:'Mark First piece not packed'}).click();
 await expect(a.getByText('2 pending',{exact:true})).toBeVisible();
 await expect(b.getByText('No quantity left to pack')).toBeVisible();
 page.once('dialog',dialog=>dialog.accept());
 await page.getByRole('button',{name:'Mark #REOPEN not packed'}).click();
 await expect(b.getByText('2 pending',{exact:true})).toBeVisible();
});

test('start refund tracking adds multiple hashtag items with editable prices',async({page})=>{
 await page.goto('/');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 await page.getByRole('region',{name:'Buyers',exact:true}).getByRole('button',{name:/Alyssa Tan/}).click();
 await page.getByRole('button',{name:'Start refund tracking'}).click();
 const refunds=page.getByRole('region',{name:'Buyer refunds'});
 const picker=refunds.getByRole('group',{name:'Choose items to refund'});
 await picker.getByLabel('Order or hashtag').selectOption('tag:thaibookfair');
 await picker.getByRole('checkbox',{name:/Acrylic stand/}).check();
 await picker.getByRole('checkbox',{name:/Photocard set/}).check();
 await picker.getByRole('button',{name:'Add selected items (2)'}).click();
 await expect(picker).toHaveCount(0);
 const prices=refunds.getByRole('group',{name:'Refund item',exact:true}).getByLabel('Total refund cost');
 await expect(prices.nth(0)).toHaveValue('24');
 await expect(prices.nth(1)).toHaveValue('10');
 await prices.nth(1).fill('13.50');
 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(refunds.getByRole('status')).toHaveText('Saved to Google Sheets');
 await expect(refunds.getByRole('group',{name:'Photocard set',exact:true}).getByLabel('Total refund cost')).toHaveValue('13.50');

 await page.getByRole('button',{name:'Buyers',exact:true}).last().click();
 await page.getByRole('region',{name:'Buyers',exact:true}).getByRole('button',{name:/Sarah Lee/}).click();
 await page.getByRole('button',{name:'Start refund tracking'}).click();
 await picker.getByLabel('Order or hashtag').selectOption({label:'Character collection'});
 await picker.getByRole('checkbox',{name:/Character keychain/}).check();
 await picker.getByRole('button',{name:'Add selected items (1)'}).click();
 const namedOrderItem=refunds.getByRole('group',{name:'Refund item',exact:true});
 await expect(refunds.getByRole('region',{name:'Character collection'})).toBeVisible();
 await expect(namedOrderItem.getByLabel('Total refund cost')).toHaveValue('32');
 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(refunds.getByRole('status')).toHaveText('Saved to Google Sheets');
});

test('buyer tabs and loaded orders survive links, refresh and browser history',async({page})=>{
 await page.goto('/buyers/101/refunds');
 await expect(page.getByLabel('Admin password')).toBeVisible();
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 const buyerNav=page.getByRole('navigation',{name:'Buyer sections'});
 const workspaceNav=page.getByRole('navigation',{name:'Workspace sections'});
 await expect(page).toHaveURL(/\/buyers\/101\/refunds$/);
 await expect(page.getByRole('heading',{name:'Alyssa Tan'})).toBeVisible();
 await expect(page.getByRole('region',{name:'Buyer refunds'})).toBeVisible();
 await buyerNav.getByRole('button',{name:'Packing'}).click();
 await expect(page).toHaveURL(/\/buyers\/101\/packing$/);
 await page.getByRole('checkbox',{name:/thaibookfair/i}).check();
 await page.getByRole('button',{name:'Load 1 order'}).click();
 await expect(page).toHaveURL(/\/buyers\/101\/packing\?order=b1$/);
 await expect(page.locator('.pw-loaded').getByText('Acrylic stand',{exact:true})).toBeVisible();
 await page.reload();
 await expect(page.locator('.pw-loaded').getByText('Acrylic stand',{exact:true})).toBeVisible();
 await buyerNav.getByRole('button',{name:'Refunds',exact:true}).click();
 await expect(page).toHaveURL(/\/buyers\/101\/refunds\?order=b1$/);
 await page.goBack();
 await expect(page.locator('.pw-loaded').getByText('Acrylic stand',{exact:true})).toBeVisible();
 await page.goForward();
 await expect(page.getByRole('region',{name:'Buyer refunds'})).toBeVisible();
 await workspaceNav.getByRole('button',{name:'Hashtags',exact:true}).click();
 await page.getByRole('button',{name:'#thaibookfair',exact:true}).click();
 await expect(page).toHaveURL(/\/hashtags\?hashtag=%23thaibookfair$/);
 await page.reload();
 await expect(page.getByRole('region',{name:'Buyers under #thaibookfair'}).getByRole('button',{name:/Alyssa Tan/})).toBeVisible();
});


test('a priced packing draft can be sent for refund without saving the order first',async({page})=>{
 await page.goto('/');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 await page.getByRole('region',{name:'Buyers',exact:true}).getByRole('button',{name:/Alyssa Tan/}).click();
 await page.getByRole('checkbox',{name:/thaibookfair/i}).check();
 await page.getByRole('button',{name:'Load 1 order'}).click();
 await page.getByRole('button',{name:'Add items',exact:true}).click();
 const form=page.locator('.pw-item-form');
 await form.getByLabel('Item name').fill('Priced draft sample');
 await form.getByLabel('Quantity',{exact:true}).fill('2');
 await form.getByLabel('Total cost (SGD)').fill('19.50');
 await form.getByRole('button',{name:'Add to draft'}).click();
 await page.getByRole('button',{name:'Send Priced draft sample for refund'}).click();
 await page.getByRole('dialog',{name:'Send for refund'}).getByRole('button',{name:'Send for refund'}).click();
 await expect(page.locator('.pw-notice')).toHaveText('Item saved and added to Refunds.');
 await page.getByRole('navigation',{name:'Buyer sections'}).getByRole('button',{name:'Refunds',exact:true}).click();
 const item=page.getByRole('group',{name:'Priced draft sample',exact:true});
 await expect(item.getByLabel('Total refund cost')).toHaveValue('9.75');
 await expect(item.getByLabel('Quantity')).toHaveValue('1');
});

test('select multiple buyers in Other refunds and move them to Vinny to check',async({page})=>{
 await page.goto('/refunds');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 const other=page.locator('details.pw-refund-group');
 await other.locator(':scope > summary').click();
 const session=await (await page.request.get('/api/auth/session')).json();
 for(const buyer of ['101','104']){
  const result=await page.request.put('/api/packing-workspace/buyers/'+buyer+'/refunds',{
   headers:{'X-CSRF-Token':session.csrf},data:{request_id:crypto.randomUUID(),lines:[{
    id:crypto.randomUUID(),revision:0,name:'Buyer review fixture',quantity:1,cost:{currency:'SGD',amount:'5'},
   }]},
  });
  expect(result.ok(),await result.text()).toBe(true);
 }
 await page.reload();
 await other.locator(':scope > summary').click();
 await other.getByRole('checkbox',{name:'Select Alyssa Tan for Vinny to check'}).check();
 await other.getByRole('checkbox',{name:'Select Kai Chen for Vinny to check'}).check();
 await other.getByRole('button',{name:'Move to Vinny to check (2)'}).click();
 await expect(page.getByRole('status')).toHaveText(/Moved [0-9]+ refund lines for 2 buyers to Vinny to check\./);
 const review=page.getByRole('region',{name:'Vinny to check',exact:true});
 await expect(review.locator('summary').filter({hasText:'Alyssa Tan'})).toBeVisible();
 await expect(review.locator('summary').filter({hasText:'Kai Chen'})).toBeVisible();
 await expect(other.getByRole('checkbox',{name:'Select Jasmine Lim for Vinny to check'})).toBeVisible();
});

test('negative refund lines offset a buyer’s refund total',async({page})=>{
 await page.goto('/buyers/104/refunds');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 const refunds=page.getByRole('region',{name:'Buyer refunds'});
 const add=async(name:string,cost:string)=>{
  await refunds.getByRole('button',{name:'Add item',exact:true}).click();
  const line=refunds.getByRole('group',{name:'Refund item',exact:true}).last();
  await line.getByLabel('Item name').fill(name);
  await line.getByLabel('Total refund cost').fill(cost);
 };
 await add('Refund offset test item','25.00');
 await add('Offset from other order','-7.50');
 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(refunds.getByRole('status')).toHaveText('Saved to Google Sheets');
 await expect(refunds.getByRole('group',{name:'Offset from other order'}).getByLabel('Total refund cost')).toHaveValue('-7.50');
 await page.getByRole('navigation',{name:'Workspace sections'}).getByRole('button',{name:'Refunds',exact:true}).click();
 await page.getByRole('textbox',{name:'Search buyers'}).fill('Kai Chen');
 const group=page.locator('details.pw-refund-group');
 await group.locator(':scope > summary').click();
 const buyer=group.locator('.pw-refund-row > summary').filter({hasText:'Kai Chen'});
 await expect(buyer).toContainText('$17.50');
 await buyer.click();
 await expect(group.locator('article').filter({hasText:'Offset from other order'})).toContainText('-$7.50');
});

test('a stale refund draft can be reviewed and saved without losing newer fields',async({page})=>{
 await page.goto('/buyers/104/refunds');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 const refunds=page.getByRole('region',{name:'Buyer refunds'});
 await refunds.getByRole('button',{name:'Add item',exact:true}).click();
 const draft=refunds.getByRole('group',{name:'Refund item',exact:true});
 await draft.getByLabel('Item name').fill('Conflict test item');
 await draft.getByLabel('Total refund cost').fill('20');
 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(refunds.getByRole('status')).toHaveText('Saved to Google Sheets');
 const line=refunds.getByRole('group',{name:'Conflict test item',exact:true});
 await line.getByLabel('Total refund cost').fill('18');
 const session=await (await page.request.get('/api/auth/session')).json();
 const endpoint='/api/packing-workspace/buyers/104/refunds';
 const latest=(await (await page.request.get(endpoint)).json()).refunds.find((row:{description:string})=>row.description==='Conflict test item');
 const changed=await page.request.put(endpoint,{headers:{'X-CSRF-Token':session.csrf},data:{
  request_id:crypto.randomUUID(),lines:[{id:latest.id,revision:latest.revision,notes:'New note from another tab'}],
 }});
 expect(changed.ok(),await changed.text()).toBe(true);

 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 const review=refunds.getByRole('region',{name:'Review refund changes'});
 await expect(review.getByText(/Saved: SGD 20.*Your draft: SGD 18/)).toBeVisible();
 await expect(refunds.getByRole('button',{name:'Save to Google Sheets'})).toBeDisabled();
 await review.getByRole('button',{name:'Keep my edits'}).click();
 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(refunds.getByRole('status')).toHaveText('Saved to Google Sheets');
 await expect(line.getByLabel('Total refund cost')).toHaveValue('18');
 await line.locator('summary').click();
 await expect(line.getByLabel('Note')).toHaveValue('New note from another tab');
});

test('refund buyer cards show saved review flags',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 await page.goto('/refunds?q=Jasmine');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 const other=page.locator('details.pw-refund-group > summary');
 const buyer=page.locator('details.pw-refund-row > summary').filter({hasText:'Jasmine Lim'});
 await other.click();
 await buyer.click();
 const flag=page.getByLabel('Buyer review flag');
 await flag.selectOption('to_go_through');
 await expect(page.getByRole('button',{name:/To go through · Edit refund note for Jasmine Lim/})).toBeVisible();
 await flag.selectOption('confirmed');
 await expect(page.getByRole('button',{name:/Confirmed · Edit refund note for Jasmine Lim/})).toBeVisible();
 await page.getByRole('button',{name:/Confirmed · Edit refund note for Jasmine Lim/}).click();
 const dialog=page.getByRole('dialog',{name:'Refund note for Jasmine Lim'});
 await dialog.getByLabel('Refund note').fill('Unsure if #CF23 PO under abc is fulfilled');
 await dialog.getByRole('button',{name:'Save note'}).click();
 await expect(dialog).toHaveCount(0);
 await page.reload();
 await other.click();
 await expect(page.getByRole('button',{name:/Confirmed · Edit refund note for Jasmine Lim/})).toBeVisible();
 await expect(buyer).toContainText('Amount pending');
 const preview=buyer.getByText(': Unsure if #CF23 PO under abc is fulfilled',{exact:true});
 await expect(preview).toBeHidden();
 await page.setViewportSize({width:1200,height:844});
 await expect(preview).toBeVisible();
 await page.setViewportSize({width:390,height:844});
 await page.getByRole('button',{name:/Confirmed · Edit refund note for Jasmine Lim/}).click();
 await expect(dialog.getByLabel('Refund note')).toHaveValue('Unsure if #CF23 PO under abc is fulfilled');
 expect(await page.locator('body').evaluate(el=>el.scrollWidth)).toBeLessThanOrEqual(390);
});

test('Hashtags search finds a named order without a hashtag',async({page})=>{
 await page.goto('/hashtags');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 await page.getByRole('textbox',{name:'Search orders or hashtags'}).fill('character collection');
 await page.getByRole('button',{name:'Character collection',exact:true}).click();
 await expect(page).toHaveURL(/\/hashtags\?orderId=b3$/);
 await page.reload();
 const buyers=page.getByRole('region',{name:'Buyers under Character collection'});
 await expect(buyers.getByRole('button',{name:/Sarah Lee/})).toBeVisible();
 await expect(buyers.getByRole('button',{name:/Alyssa Tan/})).toHaveCount(0);
 await buyers.getByRole('button',{name:/Sarah Lee/}).click();
 await expect(page.getByRole('textbox',{name:'Search buyer hashtags'})).toHaveValue('Character collection');
 await expect(page.getByRole('checkbox',{name:'Character collection',exact:true})).toBeVisible();
});

test('MMU opens buyer checklists on demand and syncs four locally saved ticks',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 await page.goto('/mmu');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 const queue=page.getByRole('region',{name:'Saturday MMU queue'});
 await queue.getByRole('button',{name:'Add usernames'}).click();
 await page.getByLabel('Paste usernames').fill('@sunnyside');
 await page.getByRole('button',{name:'Add to MMU'}).click();
 const buyer=queue.locator('.pw-mmu-buyer').filter({hasText:'Sarah Lee'});
 await buyer.locator('summary').click();
 await buyer.getByRole('button',{name:'Enter buyer'}).click();
 await expect(page).toHaveURL(/\/buyers\/106\/packing\?from=mmu$/);
 await page.getByRole('checkbox',{name:/thaibookfair/i}).check();
 await page.getByRole('button',{name:'Load 1 order'}).click();
 await page.getByRole('button',{name:'Add To pack unit to Acrylic stand'}).click();
 await page.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(page.locator('.pw-notice')).toHaveText('Saved to Google Sheets.');

 const session=await (await page.request.get('/api/auth/session')).json();
 const headers={'X-CSRF-Token':session.csrf};
 const sheet='https://docs.google.com/spreadsheets/d/demo/edit';
 const update=await page.request.patch('/api/packing-workspace/orders/b1',{
  headers,data:{hashtag:'#thaibookfair',original_hashtag:'#thaibookfair',spreadsheet_url:sheet,scope:'order'},
 });
 expect(update.ok()).toBe(true);
 const report=await page.request.put('/api/packing-workspace/buyers/106/missing-report',{
  headers,data:{id:crypto.randomUUID(),reference:'#vininstocks',lines:['Charm','Pin','Print'].map(name=>({
   id:crypto.randomUUID(),name,quantity:1,status:'to_pack',
  }))},
 });
 expect(report.ok()).toBe(true);
 await page.getByRole('button',{name:'MMU',exact:true}).last().click();
 await expect(page).toHaveURL(/\/mmu$/);
 const tags=buyer.locator('.pw-mmu-buyer-tags');
 await expect(tags).toContainText('Missing #vininstocks');
 await expect(tags).toContainText('To pack: #thaibookfair');
 await expect(tags).toBeVisible();
 await page.setViewportSize({width:1200,height:844});
 await expect(tags).toBeVisible();
 await page.setViewportSize({width:390,height:844});
 await buyer.locator('summary').click();
 await expect(buyer.getByRole('link',{name:/Open spreadsheet for Acrylic stand/})).toHaveAttribute('href',sheet);
 await expect(buyer.getByRole('link',{name:/Open spreadsheet for Charm/})).toHaveCount(0);
 const charm=buyer.getByRole('checkbox',{name:/Missing item.*Charm/});
 await charm.check();
 await expect(buyer.locator('li.packed').filter({hasText:'Charm'})).toHaveCount(1);
 await page.reload();
 await buyer.locator('summary').click();
 await expect(charm).toBeChecked();
 await buyer.getByRole('checkbox',{name:/Missing item.*Pin/}).check();
 await buyer.getByRole('checkbox',{name:/Missing item.*Print/}).check();

 let completeSave!:()=>void;
 const waitForRelease=new Promise<void>(resolve=>{completeSave=resolve});
 let attempts=0;
 await page.route('**/api/packing-workspace/mmu/checklist',async route=>{
  expect(route.request().postDataJSON().ticks).toHaveLength(4);
  if(++attempts===1){
   await waitForRelease;
   return route.fulfill({status:502,json:{detail:'Test Sheets rejection'}});
  }
  await route.continue();
 });
 await buyer.getByRole('checkbox',{name:/Acrylic stand/}).check();
 await expect(page.getByRole('dialog',{name:'Saving packing checklist'})).toBeVisible();
 completeSave();
 await expect(queue.getByRole('alert')).toHaveText('Test Sheets rejection');
 await expect(buyer.locator('li.packed').filter({hasText:/Charm|Pin|Print|Acrylic stand/})).toHaveCount(4);
 await queue.getByRole('button',{name:'Retry sync'}).click();
 await expect(page.getByText('Packing checklist saved.')).toBeVisible();
 await expect(buyer).toHaveClass(/is-packed/);
 await page.reload();
 await buyer.locator('summary').click();
 await expect(buyer.locator('li.packed').filter({hasText:/Charm|Pin|Print|Acrylic stand/})).toHaveCount(4);
});

test('MMU shows all packing hashtags in the compact summary on mobile and desktop',async({page})=>{
 await page.route('**/api/packing-workspace/mmu',route=>route.fulfill({json:{
  date:'2026-12-19',workspace_key:'all-tags-test',entries:[{
   id:'all-tags',handle:'@testbuyer',buyer_id:'testbuyer',name:'Multiple hashtag buyer',status:'not_started',
   tags:[],missing_references:[],has_missing:false,
   packing_references:['#first_order','#second_order','#third_order','#fourth_order'],
  }],
 }}));
 await page.setViewportSize({width:390,height:844});
 await page.goto('/mmu');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in'}).click();
 const line=page.locator('.pw-mmu-buyer-tags');
 await expect(line).toHaveText('To pack: #first_order · #second_order · #third_order · #fourth_order');
 await expect(line).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 expect(await line.evaluate(element=>element.scrollHeight<=element.clientHeight&&element.scrollWidth<=element.clientWidth)).toBe(true);
 await page.setViewportSize({width:1200,height:844});
 await expect(line).toBeVisible();
 expect(await line.evaluate(element=>element.scrollHeight<=element.clientHeight&&element.scrollWidth<=element.clientWidth)).toBe(true);
});

import {test,expect} from '@playwright/test';

test('admin reconciles an item and checks both views',async({page})=>{
 const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto('/e2e/legacy-admin.html');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Dashboard'})).toBeVisible();
 await page.getByRole('button',{name:'Buyers',exact:true}).click();
 await page.screenshot({path:'data/qa-buyers-portal.png',fullPage:true});
 const search=page.getByRole('textbox',{name:'Search workspace'});
 await search.pressSequentially('oldalyssa');
 await expect(search).toHaveValue('oldalyssa');
 await page.getByText('Alyssa Tan',{exact:true}).click();
 await expect(page.getByRole('heading',{name:'Buyer profile',exact:true})).toBeVisible();
 await expect(page.locator('.purchased-section').getByText('Acrylic stand',{exact:true})).not.toBeVisible();
 await page.locator('details.bill-detail').filter({has:page.getByRole('heading',{name:'Thai Book Fair',exact:true})}).locator('summary').first().click();
 const row=page.locator('tr').filter({has:page.getByText('Acrylic stand',{exact:true})}).first();
 await expect(row.getByRole('combobox')).toHaveValue('');
 await row.getByRole('combobox').selectOption('e1');
 await row.getByRole('button',{name:'Receive',exact:true}).click();
 await expect(page.getByRole('status').filter({hasText:'item record updated'})).toBeVisible();
 await expect(page.locator('tr').filter({has:page.getByText('Acrylic stand',{exact:true})}).first()).toContainText('2 received');
 await page.getByRole('button',{name:'Jump to packing',exact:true}).click();
 await expect(page.locator('.purchased-section')).not.toHaveAttribute('open','');
 await expect(page.getByRole('heading',{name:'Packing history',exact:true})).toBeInViewport();
 await page.locator('.purchased-summary').click();
 await expect(row).toContainText('2 received');
 await row.getByRole('button',{name:'View item and history'}).click();
 await page.getByRole('button',{name:'Flag missing for next MMU',exact:true}).click();
 await expect(page.locator('.report-picker-toggle')).toContainText('1 selected');
 await expect(page.getByRole('checkbox',{name:'Report missing Acrylic stand',exact:true})).toBeChecked();
 await page.getByRole('tab',{name:'Reports',exact:true}).click();
 await page.screenshot({path:'data/qa-buyer-compact.png',fullPage:true});
 await page.getByRole('tab',{name:'Pack for MMU',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Missing items & next-MMU notes',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Dashboard',exact:true}).click();
 await page.getByRole('button',{name:'Dismiss notification'}).click();
 await page.screenshot({path:'data/qa-dashboard.png',fullPage:true});
 expect(errors).toEqual([]);
});

test('mobile navigation and protected session',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 await page.goto('/e2e/legacy-admin.html');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Dashboard'})).toBeVisible();
 await page.getByRole('button',{name:'Open navigation'}).click();
 await page.locator('aside').getByRole('button',{name:'MMU',exact:true}).click();
 await expect(page.getByRole('heading',{name:'MMU',exact:true})).toBeVisible();
});

test('mapping preview and reusable templates work with fixtures',async({page})=>{
 await page.goto('/e2e/legacy-admin.html');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.getByRole('button',{name:'Spreadsheet Sources',exact:true}).click();
 await page.getByRole('button',{name:'Configure / retry',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Spreadsheet mapping',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Preview extraction',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Extraction preview',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Save as template',exact:true}).click();
 await page.getByLabel('Template name',{exact:true}).fill('Reusable test mapping');
 await page.getByRole('button',{name:'Save changes',exact:true}).click();
 await expect(page.getByRole('combobox',{name:'Reusable mapping template'}).getByRole('option',{name:'Reusable test mapping'})).toBeAttached();

});

test('packing selection receives whole orders and stays handled after reload',async({page})=>{
 await page.goto('/e2e/legacy-admin.html');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.getByRole('button',{name:'Buyers',exact:true}).click();
 await page.getByText('Alyssa Tan',{exact:true}).click();
 await page.getByRole('button',{name:'Jump to packing',exact:true}).click();
 const entry=page.locator('.packing-entry').first();
 await expect(entry.getByText('Needs handling',{exact:true})).toBeVisible();
 await expect(entry.getByRole('button',{name:'Resolve',exact:true})).toHaveCount(0);
 await entry.getByText('Original packing message',{exact:true}).click();
 await expect(entry.locator('pre')).toContainText('Thai Book Fair');
 await entry.getByRole('button',{name:'Resolve items',exact:true}).click();
 await entry.getByLabel('Search orders to collect').fill('Thai Book Fair');
 await entry.getByRole('button',{name:'Choose items in Thai Book Fair',exact:true}).click();
 const choice=entry.locator('.packing-order-choice');
 await expect(choice).toHaveCSS('display','grid');
 const orderBox=await choice.boundingBox();
 expect(orderBox!.height).toBeLessThan(65);
 const itemChoice=entry.locator('.packing-item-option').first();
 await expect(itemChoice).toHaveCSS('display','grid');
 const itemBox=await itemChoice.boundingBox();
 expect(itemBox!.height).toBeLessThan(65);
 await itemChoice.getByRole('checkbox').check();
 await expect(entry.locator('.packing-confirm')).toContainText('1 selected');
 await expect(entry.getByRole('checkbox',{name:'Collect order Thai Book Fair',exact:true})).toHaveJSProperty('indeterminate',true);
 await page.screenshot({path:'data/qa-packing-picker-desktop.png',fullPage:true});
 await page.setViewportSize({width:390,height:844});
 await expect(choice).toHaveCSS('display','grid');
 await expect(itemChoice).toHaveCSS('display','grid');
 const mobileBox=await itemChoice.boundingBox();
 expect(mobileBox!.height).toBeLessThan(90);
 await page.screenshot({path:'data/qa-packing-picker-mobile.png',fullPage:true});
 await page.setViewportSize({width:1280,height:720});
 await entry.getByRole('checkbox',{name:'Collect order Thai Book Fair',exact:true}).check();
 await expect(entry.getByRole('button',{name:'Mark selected as received',exact:true})).toBeEnabled();
 await entry.getByRole('button',{name:'Mark selected as received',exact:true}).click();
 await expect(entry.getByText('Handled',{exact:true})).toBeVisible();
 await expect(entry).not.toHaveAttribute('open','');
 await page.locator('.purchased-summary').click();
 const bill=page.locator('details.bill-detail').filter({has:page.getByRole('heading',{name:'Thai Book Fair',exact:true})});
 await bill.locator('summary').first().click();
 await expect(bill.getByText('2 received',{exact:true})).toHaveCount(2);
 await bill.getByRole('button',{name:'Edit order name',exact:true}).click();
 await page.getByLabel('Bill name',{exact:true}).fill('Thai Book Fair collection');
 await page.getByRole('button',{name:'Save changes',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Thai Book Fair collection',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Jump to packing',exact:true}).click();
 await page.screenshot({path:'data/qa-packing-handled.png',fullPage:true});
 await page.reload();
 await page.getByRole('button',{name:'Buyers',exact:true}).click();
 await page.getByText('Alyssa Tan',{exact:true}).click();
 await expect(page.locator('.packing-entry').getByText('Handled',{exact:true})).toBeVisible();
 await expect(page.locator('.packing-entry')).not.toHaveAttribute('open','');
 await page.locator('.packing-entry>summary').click();
 await page.getByRole('button',{name:'Delete message',exact:true}).click();
 await expect(page.locator('.packing-entry')).toHaveCount(0);
 await expect(page.locator('.buyer-record-toolbar')).toContainText('unsaved change');
 await page.getByRole('button',{name:'Save all changes',exact:true}).click();
 await expect(page.locator('.buyer-record-toolbar')).toContainText('All changes saved to server');
 await page.reload();
 await page.getByRole('button',{name:'Buyers',exact:true}).click();
 await page.getByText('Alyssa Tan',{exact:true}).click();
 await expect(page.locator('.packing-entry')).toHaveCount(0);
 const receivedBill=page.locator('details.bill-detail').filter({has:page.getByRole('heading',{name:'Thai Book Fair collection',exact:true})});
 await receivedBill.locator('summary').first().click();
 await expect(receivedBill.getByText('2 received',{exact:true})).toHaveCount(2);
});

test('pasted spreadsheet text previews then imports without duplicate quantities',async({page})=>{
 await page.goto('/e2e/legacy-admin.html');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.getByRole('button',{name:'Buyers',exact:true}).click();
 await page.getByText('Alyssa Tan',{exact:true}).click();
 const bill=page.locator('details.bill-detail').first();
 await bill.locator('summary').first().click();
 await bill.getByText('Paste spreadsheet rows',{exact:true}).click();
 const paste=bill.locator('.paste-items');
 await paste.getByRole('textbox',{name:'Pasted spreadsheet rows'}).fill('Item\tQty\tPrice\tTotal\nPasted test badge\t2\t3\t6');
 await paste.getByRole('button',{name:'Preview items',exact:true}).click();
 await expect(paste.locator('tbody')).toContainText('Pasted test badge');
 await expect(bill.locator('.item-table')).not.toContainText('Pasted test badge');
 await paste.getByRole('button',{name:'Import these items',exact:true}).click();
 await expect(paste.getByRole('status')).toContainText('1 item rows added');
 const row=bill.locator('.item-table tr').filter({hasText:'Pasted test badge'});
 await expect(row).toHaveCount(1);
 await expect(row).toContainText('2 pending');
 await paste.getByRole('button',{name:'Import these items',exact:true}).click();
 await expect(paste.getByRole('status')).toContainText('0 item rows added; 1 already imported');
 await expect(row).toHaveCount(1);
 await paste.getByRole('textbox',{name:'Pasted spreadsheet rows'}).fill('Item\tQty\nAnother badge\tunknown');
 await expect(paste.getByRole('button',{name:'Import these items',exact:true})).toHaveCount(0);
 await paste.getByRole('button',{name:'Preview items',exact:true}).click();
 await expect(paste.getByRole('alert')).toContainText('Quantity must be an explicit positive whole number');
 await expect(paste.getByRole('button',{name:'Import these items',exact:true})).toBeDisabled();
 await page.screenshot({path:'data/qa-pasted-items.png',fullPage:true});
 await page.reload();
 await page.getByRole('button',{name:'Buyers',exact:true}).click();
 await page.getByText('Alyssa Tan',{exact:true}).click();
 const restored=page.locator('details.bill-detail').first();
 await restored.locator('summary').first().click();
 await expect(restored.locator('.item-table tr').filter({hasText:'Pasted test badge'})).toContainText('2 pending');
});

test('old orders can be collected without extracting or creating items',async({page})=>{
 let collected=false;
 await page.route('**/api/data',async route=>{
  const response=await route.fetch(),data=await response.json();
  data.tables.Master_Bills.push({id:'old-order-ui',bill_name:'Old 2024 order',source_type:'direct'});
  data.tables.Buyer_Bills.push({id:'old-buyer-bill-ui',master_bill_id:'old-order-ui',buyer_id:'101',...(collected?{collection_status:'collected',collected_on:'2024-08-04'}:{})});
  data.tables.Packing_Notifications.push({id:'old-packing-ui',buyer_id:'101',message_date:'2024-08-04',original_message:'This is a packing message! Old 2024 order',...(collected?{handling_status:'handled',unitemized_bill_ids:['old-order-ui'],handled_bill_ids:['old-order-ui']}:{})});
  await route.fulfill({response,json:data});
 });
 await page.route('**/api/packing/old-packing-ui/receive',async route=>{
  const body=route.request().postDataJSON();
  expect(body.item_ids).toEqual([]);
  expect(body.unitemized_bill_ids).toEqual(['old-order-ui']);
  collected=true;
  await route.fulfill({json:{received_quantity:0,packing:{handling_status:'handled'},history_ids:[]}});
 });
 await page.goto('/e2e/legacy-admin.html');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.getByRole('button',{name:'Buyers',exact:true}).click();
 await page.getByText('Alyssa Tan',{exact:true}).click();
 await page.getByRole('button',{name:'Jump to packing',exact:true}).click();
 const packing=page.locator('.packing-entry').filter({hasText:'4 Aug 2024'});
 await packing.getByRole('button',{name:'Resolve items',exact:true}).click();
 await packing.getByRole('textbox',{name:'Search orders to collect'}).fill('Old 2024 order');
 const choice=packing.getByRole('checkbox',{name:'Collect order Old 2024 order',exact:true});
 await expect(choice).toBeEnabled();
 await choice.check();
 await expect(packing).toContainText('without creating items or quantities');
 await packing.getByRole('button',{name:'Mark selected as collected',exact:true}).click();
 await expect(packing.getByText('Handled',{exact:true})).toBeVisible();
 await expect(packing).not.toHaveAttribute('open','');
 await page.locator('.purchased-summary').click();
 const bill=page.locator('.bill-detail').filter({has:page.getByRole('heading',{name:'Old 2024 order',exact:true})});
 await expect(bill).toContainText('Collected (order record)');
 await bill.locator('summary').first().click();
 await expect(bill).toContainText('Order marked collected on 4 Aug 2024 without item records.');
 await expect(bill.locator('.item-table')).toHaveCount(0);
 await page.screenshot({path:'data/qa-old-order-collected.png',fullPage:true});
});

test('MMU roster opens packing tab, generates a partial message and tracks packed status',async({page})=>{
 const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto('/e2e/legacy-admin.html');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 const nav=page.locator('aside nav');
 await expect(nav.getByRole('button')).toHaveText(['Dashboard','Buyers','MMU','Follow up','Buyer submissions','Telegram Import','Spreadsheet Sources','Settings']);
 await nav.getByRole('button',{name:'MMU',exact:true}).click();
 if(!await page.getByLabel('MMU name',{exact:true}).isVisible())await page.getByText('Create MMU buyer list',{exact:true}).click();
 await page.getByLabel('MMU name',{exact:true}).fill('December test MMU');
 await page.getByLabel('Buyer names or usernames',{exact:true}).fill('@qye1dhds\nJasmine Lim\nNot a real buyer');
 await page.getByRole('button',{name:'Create buyer table',exact:true}).click();
 const alyssa=page.locator('tr').filter({has:page.getByRole('button',{name:/Alyssa Tan/})});
 await expect(alyssa).toContainText('To pack');
 await expect(page.locator('tr').filter({hasText:'Not a real buyer'})).toContainText('Match buyer');
 await alyssa.getByRole('button',{name:'Pack for MMU',exact:true}).click();
 await expect(page.getByRole('tab',{name:'Pack for MMU',exact:true})).toHaveAttribute('aria-selected','true');
 await page.getByRole('tab',{name:'Add missing item',exact:true}).click();
 await page.getByLabel('Hashtag or order name',{exact:true}).fill('thaibookfair');
 await page.getByLabel('Missing item / notes',{exact:true}).fill('Urgent badge replacement');
 await page.getByRole('combobox',{name:'Or existing reference photo',exact:true}).selectOption({index:1});
 await page.getByRole('button',{name:'Save missing report',exact:true}).click();
 await expect(page.locator('.urgent-pack')).toContainText('Urgent badge replacement');
 await expect(page.locator('.urgent-pack img').first()).toBeVisible();
 const urgent=page.getByRole('checkbox',{name:'Pack missing report Urgent badge replacement',exact:true});
 const replacement=page.locator('.urgent-pack>.padded').filter({hasText:'Urgent badge replacement'});
 await replacement.locator('summary').click();
 await replacement.getByLabel('Replacement arrived quantity',{exact:true}).fill('1');
 await replacement.getByLabel('Replacement secured quantity',{exact:true}).fill('1');
 await replacement.getByRole('button',{name:'Save replacement availability',exact:true}).click();
 await urgent.check();
 const qty=page.getByRole('spinbutton',{name:'Pack quantity Unsleep tote bag',exact:true});
 if(!await qty.isVisible())await page.locator('details.mmu-order').filter({has:page.locator('input[aria-label="Pack quantity Unsleep tote bag"]')}).locator('summary').first().click();
 await expect(qty).toBeVisible();
 await qty.fill('1');
 const message=page.getByRole('textbox',{name:'Generated packing message',exact:true});
 await expect(message).toHaveValue(/This is a packing message from Oshikatsu World!/);
 await expect(message).toHaveValue(/#unsleep \(partial\)/);
 await expect(message).toHaveValue(/Unsleep tote bag/);
 await expect(message).toHaveValue(/Urgent badge replacement/);
 await expect(message).not.toHaveValue(/Acrylic stand/);
 await page.getByRole('button',{name:'Save draft',exact:true}).click();
 await expect(message).toHaveValue(/Urgent badge replacement/);
 await expect(page.getByRole('button',{name:'Mark packed',exact:true})).toBeEnabled();
 await page.screenshot({path:'data/qa-mmu-packing.png',fullPage:true});
 await page.getByRole('button',{name:'Mark packed',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Packed for this MMU',exact:true})).toBeVisible();
 await nav.getByRole('button',{name:'MMU',exact:true}).click();
 await expect(page.locator('tr').filter({has:page.getByRole('button',{name:/Alyssa Tan/})})).toContainText('Packed');
 await expect(page.locator('tr').filter({has:page.getByRole('button',{name:/Jasmine Lim/})})).toContainText('To pack');
 await page.reload();
 await page.locator('aside nav').getByRole('button',{name:'MMU',exact:true}).click();
 await expect(page.locator('tr').filter({has:page.getByRole('button',{name:/Alyssa Tan/})})).toContainText('Packed');
 await page.screenshot({path:'data/qa-mmu-roster.png',fullPage:true});
 expect(errors).toEqual([]);
});

test('mobile missing-report tab creates a not-imported buyer and reuses it for later reports',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 await page.goto('/e2e/legacy-admin.html');await page.getByLabel('Admin password').fill('demo-admin');await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.getByRole('button',{name:'Open navigation'}).click();await page.locator('aside').getByRole('button',{name:'Buyers',exact:true}).click();
 await page.getByRole('tab',{name:'Add missing item',exact:true}).click();
 await page.getByLabel('Username without @',{exact:true}).fill('mobile_claim_buyer');
 await expect(page.locator('.lookup-result')).toContainText('New buyer');
 await page.getByRole('button',{name:'Continue to report',exact:true}).click();
 await page.getByLabel('Description',{exact:true}).fill('Missing old badge, pack next MMU');
 await page.getByRole('combobox',{name:'Or existing reference photo',exact:true}).selectOption({index:1});
 await page.getByRole('button',{name:'Add missing report',exact:true}).click();
 await expect(page.getByRole('status')).toContainText('Buyer registered as Not imported');
 await page.getByRole('button',{name:'Visit buyer · Order handling',exact:true}).click();
 await expect(page.getByRole('tab',{name:'Order handling',exact:true})).toHaveAttribute('aria-selected','true');
 await expect(page.locator('.missing-reports')).toContainText('Missing old badge, pack next MMU');
 await page.getByRole('button',{name:'Open report photo',exact:true}).first().scrollIntoViewIfNeeded();
 await page.getByRole('button',{name:'Open report photo',exact:true}).first().click();
 const photo=page.getByRole('dialog',{name:'Missing item reference photo'});
 await expect(photo.locator('img')).toBeVisible();
 await page.mouse.click(2,2);
 await expect(photo).toBeHidden();
 await page.getByRole('tab',{name:'Add missing item',exact:true}).click();
 await page.getByLabel('Hashtag or order name',{exact:true}).fill('oldshipment');
 await page.getByLabel('Missing item / notes',{exact:true}).fill('Second claim on same buyer');
 await page.getByRole('button',{name:'Save missing report',exact:true}).click();
 await expect(page.locator('.missing-reports')).toContainText('Added.');
 await page.screenshot({path:'data/qa-mobile-temporary-buyer.png',fullPage:true});
 await page.getByRole('button',{name:'Open navigation'}).click();await page.locator('aside').getByRole('button',{name:'Buyers',exact:true}).click();
 await page.getByRole('tab',{name:'Add missing item',exact:true}).click();
 await page.getByLabel('Username without @',{exact:true}).fill('mobile_claim_buyer');
 await expect(page.locator('.lookup-result')).toContainText('Existing buyer');
 await page.getByRole('button',{name:'Continue to report',exact:true}).click();
 await page.getByLabel('Description',{exact:true}).fill('Third claim without redirect');
 await page.getByRole('button',{name:'Add missing report',exact:true}).click();
 await expect(page.getByRole('status')).toContainText('Missing report saved');
 await page.getByRole('button',{name:'Go back to buyers',exact:true}).click();
 const row=page.locator('tr').filter({has:page.getByText('mobile_claim_buyer',{exact:true})});
 await expect(row).toHaveCount(1);
 await expect(page.locator('body')).toHaveJSProperty('scrollWidth',390);
});

test('Follow up contains refund requests and missing reports without mail orders',async({page})=>{
 await page.goto('/e2e/legacy-admin.html');await page.getByLabel('Admin password').fill('demo-admin');await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.locator('aside').getByRole('button',{name:'Follow up',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Follow up',exact:true})).toBeVisible();
 await expect(page.getByRole('tab',{name:'Mail orders',exact:true})).toHaveCount(0);
 await page.getByText('Add refund follow-up',{exact:true}).click();
 await page.getByLabel('Buyer username',{exact:true}).fill('qye1dhds');
 await page.getByLabel('Type the item / follow-up',{exact:true}).fill('Typed old badge refund');
 await page.getByLabel('Amount (optional)',{exact:true}).fill('6');
 await page.getByRole('button',{name:'Add follow-up',exact:true}).click();
 await expect(page.locator('.care-report').filter({hasText:'Typed old badge refund'})).toBeVisible();
 await page.getByRole('tab',{name:'Missing-item reports',exact:true}).click();
 await page.getByRole('button',{name:'Add missing-item report',exact:true}).click();
 await page.getByLabel('Username without @',{exact:true}).fill('followup_claim_buyer');
 await page.getByRole('button',{name:'Continue to report',exact:true}).click();
 await page.getByLabel('Description',{exact:true}).fill('Missing keychain reported from Follow up');
 await page.getByRole('button',{name:'Add missing report',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Added',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Back to follow-ups',exact:true}).first().click();
 await expect(page.locator('.care-report').filter({hasText:'Missing keychain reported from Follow up'})).toBeVisible();
 await page.setViewportSize({width:390,height:844});
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
});

test('temporary buyer reports can be linked to the correct imported buyer',async({page})=>{
 await page.goto('/e2e/legacy-admin.html');await page.getByLabel('Admin password').fill('demo-admin');await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Dashboard',exact:true})).toBeVisible();
 // The merge target must have a completed import; seed buyers start unimported.
 const session=await (await page.request.get('/api/auth/session')).json();
 const headers={'X-CSRF-Token':session.csrf};
 const initial=await (await page.request.get('/api/data')).json();
 if(initial.tables.Buyers.find((b:any)=>b.id==='101').historical_import_status!=='imported'){
  expect((await page.request.patch('/api/sync/buyers/101',{headers,data:{approval_status:'approved'}})).ok()).toBe(true);
  expect((await page.request.post('/api/imports',{headers,data:{buyer_ids:['101']}})).ok()).toBe(true);
 }
 await expect.poll(async()=>{const data=await (await page.request.get('/api/data')).json();return data.tables.Buyers.find((b:any)=>b.id==='101').historical_import_status}).toBe('imported');
 await page.reload();
 await page.locator('aside').getByRole('button',{name:'Buyers',exact:true}).click();
 await page.getByText('mobile_claim_buyer',{exact:true}).click();
 await page.locator('.temporary-link>summary').click();
 await page.getByLabel('Find imported buyer',{exact:true}).fill('qye1dhds');
 await page.getByRole('combobox',{name:'Imported buyer',exact:true}).selectOption('101');
 await page.getByRole('button',{name:'Move reports to this buyer',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Alyssa Tan',exact:true})).toBeVisible();
 await expect(page.locator('.missing-reports')).toContainText('Missing old badge, pack next MMU');
 await expect(page.locator('.missing-reports')).toContainText('Second claim on same buyer');
 await page.locator('aside').getByRole('button',{name:'Buyers',exact:true}).click();
 await expect(page.locator('tr').filter({hasText:'mobile_claim_buyer'})).toHaveCount(0);
});

test('collected buyers stay in the directory and new reports update tags and sort order',async({page})=>{
 await page.route('**/api/data',async route=>{
  const response=await route.fetch(),data=await response.json();
  data.tables.Items.filter((i:any)=>i.buyer_id==='106').forEach((i:any)=>i.allocations={received:i.ordered_quantity});
  await route.fulfill({response,json:data});
 });
 await page.goto('/e2e/legacy-admin.html');await page.getByLabel('Admin password').fill('demo-admin');await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.locator('aside').getByRole('button',{name:'Buyers',exact:true}).click();
 await expect(page.getByText('Sarah Lee',{exact:true})).toBeVisible();
 await page.getByRole('tab',{name:'Add missing item',exact:true}).click();
 await page.getByLabel('Username without @',{exact:true}).fill('sunnyside');
 await page.getByRole('button',{name:'Continue to report',exact:true}).click();
 let release=()=>{};
 const gate=new Promise<void>(resolve=>{release=resolve});
 await page.route('**/api/missing-inbox',async route=>{await gate;await route.continue()});
 await page.getByLabel('Description',{exact:true}).fill('New claim after collection');
 await page.getByRole('button',{name:'Add missing report',exact:true}).click();
 try{
  await expect(page.getByRole('heading',{name:'Saving…'})).toBeVisible();
  await expect(page.getByLabel('Description',{exact:true})).toBeHidden();
 }finally{release()}
 await page.getByRole('button',{name:'Go back to buyers',exact:true}).click();
 await expect(page.locator('tbody tr').first()).toContainText('Sarah Lee');
 await page.getByRole('combobox',{name:'Tag',exact:true}).selectOption('Missing items');
 await expect(page.locator('tr').filter({hasText:'Sarah Lee'})).toContainText('Missing items');
});

test('report wizard identifies multiple purchased items by hashtag on mobile',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 await page.goto('/e2e/legacy-admin.html');await page.getByLabel('Admin password').fill('demo-admin');await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.getByRole('button',{name:'Open navigation'}).click();await page.locator('aside').getByRole('button',{name:'Buyers',exact:true}).click();
 await page.getByRole('tab',{name:'Add missing item',exact:true}).click();
 await page.getByLabel('Username without @',{exact:true}).fill('qye1dhds');
 await expect(page.getByLabel('Description',{exact:true})).toHaveCount(0);
 await page.getByRole('button',{name:'Continue to report',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Report for @qye1dhds',exact:true})).toBeVisible();
 await page.getByLabel('Hashtag or order name (optional)',{exact:true}).fill('thaibookfair');
 const picker=page.locator('.report-item-picker');
 await expect(picker.getByRole('checkbox',{name:'Report missing Acrylic stand',exact:true})).toBeVisible();
 await picker.getByRole('checkbox',{name:'Report missing Acrylic stand',exact:true}).check();
 await picker.getByRole('checkbox',{name:'Report missing Photocard set',exact:true}).check();
 await picker.getByRole('button',{name:/Open report order Unsleep/}).click();
 await picker.getByRole('checkbox',{name:'Report missing Unsleep tote bag',exact:true}).check();
 await expect(page.locator('.report-selected-note')).toContainText('3 item(s) selected');
 await page.getByRole('combobox',{name:'Or existing reference photo',exact:true}).selectOption({index:1});
 await expect(page.getByRole('button',{name:'Add missing report',exact:true})).toBeEnabled();
 await expect(page.locator('body')).toHaveJSProperty('scrollWidth',390);
 await page.screenshot({path:'data/qa-mobile-report-item-picker.png',fullPage:true});
 await page.getByRole('button',{name:'Add missing report',exact:true}).click();
 await expect(page.getByRole('status')).toContainText('3 missing-item reports saved');
 await page.getByRole('button',{name:'Visit buyer · Order handling',exact:true}).click();
 const notes=page.locator('.missing-reports .missing-note');
 const acrylic=notes.filter({has:page.locator('p').filter({hasText:'Acrylic stand'})}).last();
 await expect(acrylic).toContainText('#thaibookfair');
 await acrylic.scrollIntoViewIfNeeded();await expect(acrylic.locator('.care-photo img')).toBeVisible();
 const tote=notes.filter({has:page.locator('p').filter({hasText:'Unsleep tote bag'})}).last();
 await expect(tote).toContainText('#unsleep');
 await tote.scrollIntoViewIfNeeded();await expect(tote.locator('.care-photo img')).toBeVisible();
});

test('bulk packing edit draft survives reload and failed save, then saves once and marks buyer reviewed',async({page})=>{
 const removed=new Set<string>();let saves=0;let rejectFirst=true;
 const records=[1,2,3].map(n=>({id:'bulk-false-'+n,revision:1,buyer_id:'101',message_date:'2026-01-0'+n,original_message:'Billing notice '+n+' with a future packing mention',handling_status:'announced'}));
 await page.route('**/api/data',async route=>{const response=await route.fetch(),data=await response.json();data.tables.Packing_Notifications.push(...records.filter(p=>!removed.has(p.id)));await route.fulfill({response,json:data})});
 await page.route('**/api/buyers/101/record-edits',async route=>{const body=route.request().postDataJSON();if(!body.actions.length){await route.continue();return}saves++;if(rejectFirst){rejectFirst=false;await route.fulfill({status:503,json:{detail:'Temporary save failure. Retry.'}});return}for(const action of body.actions)removed.add(action.id);await route.fulfill({json:{saved_at:new Date().toISOString(),applied:body.actions.length,reviewed:false}})});
 page.on('dialog',dialog=>dialog.accept());
 const openBuyer=async()=>{await page.locator('aside').getByRole('button',{name:'Buyers',exact:true}).click();await expect(page.getByRole('heading',{name:'Buyers',exact:true})).toBeVisible();await page.getByText('Alyssa Tan',{exact:true}).click();await expect(page.getByRole('heading',{name:'Buyer profile',exact:true})).toBeVisible()};
 await page.goto('/e2e/legacy-admin.html');await page.getByLabel('Admin password').fill('demo-admin');await page.getByRole('button',{name:'Sign in',exact:true}).click();await openBuyer();
 await page.getByRole('button',{name:'Edit messages',exact:true}).click();
 await page.getByRole('textbox',{name:'Search packing messages',exact:true}).fill('Billing notice');
 await page.getByRole('checkbox',{name:'Select shown packing messages',exact:true}).check();
 await page.getByRole('button',{name:'Mark selected for deletion',exact:true}).click();
 await expect(page.locator('.buyer-record-toolbar')).toContainText('3 unsaved change(s)');
 expect(saves).toBe(0);
 await page.reload();await openBuyer();
 await expect(page.locator('.buyer-record-toolbar')).toContainText('3 unsaved change(s)');
 await expect(page.locator('.staged-record')).toHaveCount(3);
 await page.getByRole('button',{name:'Save all changes',exact:true}).click();
 await expect(page.locator('.buyer-record-toolbar').getByRole('alert')).toContainText('Temporary save failure');
 await expect(page.locator('.staged-record')).toHaveCount(3);
 await page.getByRole('button',{name:'Save all changes',exact:true}).click();
 await expect(page.locator('.buyer-record-toolbar')).toContainText('All changes saved to server');
 expect(saves).toBe(2);
 await expect(page.locator('.staged-record')).toHaveCount(0);
 await page.getByRole('button',{name:'Mark reviewed',exact:true}).click();
 await expect(page.locator('.buyer-record-toolbar .badge')).toHaveText('Reviewed');
 await page.reload();await openBuyer();
 await expect(page.locator('.buyer-record-toolbar .badge')).toHaveText('Reviewed');
 await page.screenshot({path:'data/qa-record-editor-saved.png',fullPage:true});
});


test('bulk billing selection protects purchases and shows save and refresh progress', async ({page}) => {
 const ids = ['extra-billing-1','extra-billing-2'];
 let posted: unknown;
 let saving = false;
 let releaseSave = () => {};
 let releaseRefresh = () => {};
 const saveGate = new Promise<void>(resolve => {releaseSave = resolve});
 const refreshGate = new Promise<void>(resolve => {releaseRefresh = resolve});
 await page.route('**/api/data', async route => {
  const response = await route.fetch();
  const data = await response.json();
  if (saving) await refreshGate;
  else data.tables.Buyer_Bills.push(...ids.map((id,index) => ({
   id, revision: 1, buyer_id: '101', master_bill_id: 'b1',
   billing_date: '2026-01-0'+(index+1), source_message_id: 'extra-source-'+id,
  })));
  await route.fulfill({response,json:data});
 });
 await page.route('**/api/buyers/101/record-edits', async route => {
  posted = route.request().postDataJSON().actions;
  await saveGate;
  saving = true;
  await route.fulfill({json:{saved_at:new Date().toISOString(),applied:2,reviewed:false}});
 });
 await page.goto('/e2e/legacy-admin.html');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.locator('aside').getByRole('button',{name:'Buyers',exact:true}).click();
 await page.getByText('Alyssa Tan',{exact:true}).click();
 await page.getByRole('button',{name:'Edit messages',exact:true}).click();
 const billing = page.locator('.billing-edit-list');
 await expect(billing.getByText('Protected by purchased items').first()).toBeVisible();
 await billing.getByRole('checkbox',{name:'Select all eligible billing messages'}).check();
 await billing.getByRole('button',{name:'Queue billing deletions (2)',exact:true}).click();
 await page.getByRole('button',{name:'Save all changes',exact:true}).click();
 const toolbar = page.locator('.buyer-record-toolbar');
 try {
  await expect(toolbar.getByRole('status')).toContainText('Saving 2 changes');
  await expect(toolbar.getByRole('progressbar')).toBeVisible();
  await expect(toolbar.getByRole('button',{name:'Save all changes',exact:true})).toBeDisabled();
  releaseSave();
  await expect(toolbar.getByRole('status')).toContainText('Saved · refreshing records');
 } finally {
  releaseSave();
  releaseRefresh();
 }
 await expect(toolbar.getByRole('status')).toContainText('All changes saved to server');
 expect(posted).toEqual(ids.map(id => ({kind:'delete_billing',id,revision:1})));
});

test('missing-item photo uploads privately and is attached to the saved report', async ({page}) => {
 let imageId: string|null;
 await page.route('**/api/media/sign', route => route.fulfill({json:{
  cloud_name:'test-cloud',api_key:'test-key',signature:'test-signature',
  params:{timestamp:'123',public_id:'oshikatsu/test-photo',type:'authenticated',overwrite:'false'},
 }}));
 await page.route('https://api.cloudinary.com/v1_1/test-cloud/image/upload', async route => {
  expect(route.request().postData()).toMatch(/name="type"\r\n\r\nauthenticated/);
  await route.fulfill({headers:{'access-control-allow-origin':'*'},json:{public_id:'oshikatsu/test-photo'}});
 });
 await page.route('**/api/media/register', async route => {
  expect(route.request().postDataJSON().public_id).toBe('oshikatsu/test-photo');
  await route.fulfill({json:{id:imageId}});
 });
 await page.goto('/e2e/legacy-admin.html');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.locator('aside').getByRole('button',{name:'Buyers',exact:true}).click();
 await page.getByRole('tab',{name:'Add missing item',exact:true}).click();
 await page.getByLabel('Username without @').fill('photo_reporter');
 await page.getByRole('button',{name:'Continue to report'}).click();
 await page.getByLabel('Description',{exact:true}).fill('Missing badge with photo');
 imageId = await page.getByRole('combobox',{name:'Or existing reference photo'}).getByRole('option',{name:/shared demo illustration/}).getAttribute('value');
 expect(imageId).toBeTruthy();
 await page.getByLabel('Upload a reference photo to Cloudinary').setInputFiles({
  name:'reference.png',mimeType:'image/png',buffer:Buffer.from('mock photo bytes'),
 });
 const request = page.waitForRequest('**/api/missing-inbox');
 await page.getByRole('button',{name:'Add missing report'}).click();
 expect((await request).postDataJSON().image_ids).toEqual([imageId!]);
 await expect(page.getByRole('heading',{name:'Added',exact:true})).toBeVisible();
});

test('buyer directory combines an MMU roster with packing references and persisted tags',async({page})=>{
 await page.goto('/e2e/legacy-admin.html');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.locator('aside').getByRole('button',{name:'MMU',exact:true}).click();
 const rosterForm=page.locator('.mmu-create');
 if(await rosterForm.getAttribute('open')===null)await rosterForm.locator('summary').click();
 await page.getByLabel('MMU name',{exact:true}).fill('Upcoming meetup');
 await page.getByLabel('Buyer names or usernames',{exact:true}).fill('Alyssa Tan\nSarah Lee');
 await page.getByRole('button',{name:'Create buyer table',exact:true}).click();
 await expect(page.getByRole('combobox',{name:'MMU batch'}).locator('option:checked')).toHaveText('Upcoming meetup');
 await page.locator('aside').getByRole('button',{name:'Buyers',exact:true}).click();
 await page.getByRole('combobox',{name:'MMU roster',exact:true}).selectOption({label:'Upcoming meetup'});
 const rows=page.locator('tbody tr');
 await expect(rows).toHaveCount(2);
 const alyssa=rows.filter({hasText:'Alyssa Tan'});
 await alyssa.getByText('Edit tags',{exact:true}).click();
 await alyssa.getByRole('checkbox',{name:'Follow up',exact:true}).check();
 await expect(alyssa.locator('.buyer-flags')).toContainText('Follow up');
 await page.getByRole('combobox',{name:'Tag',exact:true}).selectOption('Follow up');
 await expect(rows).toHaveCount(1);
 await page.getByRole('combobox',{name:'Order or hashtag',exact:true}).selectOption({label:'#thaibookfair'});
 await expect(alyssa).toBeVisible();
 await alyssa.getByRole('button',{name:'Pack for MMU'}).click();
 await expect(page.getByRole('tab',{name:'Pack for MMU'})).toHaveAttribute('aria-selected','true');
 await page.getByRole('button',{name:'← Back to buyers'}).click();
 await expect(rows).toHaveCount(1);
 await page.reload();
 await page.locator('aside').getByRole('button',{name:'Buyers',exact:true}).click();
 await page.getByRole('combobox',{name:'Tag',exact:true}).selectOption('Follow up');
 await expect(rows.filter({hasText:'Alyssa Tan'}).locator('.buyer-flags')).toContainText('Follow up');
});

test('admin can mark a report for the spreadsheet export',async({page})=>{
 await page.goto('/e2e/legacy-admin.html');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.locator('aside').getByRole('button',{name:'Buyers',exact:true}).click();
 await page.getByText('Alyssa Tan',{exact:true}).click();
 const reports=page.locator('.missing-reports');
 await reports.getByRole('tab',{name:'Add missing item',exact:true}).click();
 await reports.getByLabel('Missing item / notes').fill('Private tracker test details');
 await reports.getByLabel('Public Google Sheets label (optional)').clear();
 await reports.getByRole('button',{name:'Save missing report'}).click();
 await reports.getByRole('button',{name:'Back to reports'}).click();
 const report=reports.locator('.missing-note').filter({hasText:'Private tracker test details'});
 await report.getByText('Publish to tracker',{exact:true}).click();
 await report.getByLabel('Public report label').fill('Missing test badge');
 await report.getByRole('button',{name:'Publish label'}).click();
 await expect(report.getByText('Published · Edit tracker entry')).toBeVisible();

});

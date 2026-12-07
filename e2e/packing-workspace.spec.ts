import {expect,test} from '@playwright/test';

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
 await expect(sections.getByRole('button')).toHaveText(['Buyers','Hashtags','Missing items','Refunds']);
 await expect(page.getByText('Alyssa Tan',{exact:true})).toBeVisible();
 expect(requests).not.toContain('/api/data');
 expect(requests).not.toContain('/api/packing-workspace/buyers/101');
 await sections.getByRole('button',{name:'Hashtags'}).click();
 await page.getByRole('textbox',{name:'Search hashtags'}).fill('thaibookfair');
 await page.getByRole('button',{name:'#thaibookfair',exact:true}).click();
 await page.getByRole('button',{name:/Alyssa Tan/}).click();
 await expect(page.getByRole('heading',{name:'Alyssa Tan'})).toBeVisible();
 await expect(page.getByRole('textbox',{name:'Search buyer hashtags'})).toHaveValue('#thaibookfair');
 const order=page.getByRole('checkbox',{name:/thaibookfair/i});
 await expect(order).toBeVisible();
 expect(requests).not.toContain('/api/packing-workspace/buyers/101/items');
 await order.check();
 await page.getByRole('button',{name:'Load 1 order'}).click();
 await page.getByLabel('Packed quantity for Acrylic stand').fill('1');
 await page.getByRole('button',{name:'Save locally'}).click();
 await expect(page.getByRole('status')).toContainText('Draft saved on this device');
 await page.getByRole('button',{name:'Form packing message'}).click();
 await expect(page.getByRole('textbox',{name:'Message',exact:true})).toHaveValue(/#thaibookfair/);
 await page.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(page.getByRole('status')).toContainText('Saved to Google Sheets');
 await expect(page.getByLabel('Packed quantity for Acrylic stand')).toHaveValue('1');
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
 const queue=page.getByRole('region',{name:'Saturday MMU queue'});
 await queue.getByRole('button',{name:'Add usernames'}).click();
 await page.getByLabel('Paste usernames').fill('Missing items ppl\n@vinvinclub\nNew ppl\n@qye1dhds');
 await page.getByRole('button',{name:'Add to MMU'}).click();
 await expect(queue.locator('.pw-buyer')).toHaveCount(2);
 await expect(queue.locator('.pw-buyer').first()).toContainText('@vinvinclub');
 await queue.getByRole('button',{name:'Copy list'}).click();
 await expect.poll(()=>page.evaluate(()=>navigator.clipboard.readText())).toBe('@vinvinclub\n@qye1dhds');
 await queue.getByRole('button',{name:/Alyssa Tan/}).click();
 await expect(page.getByLabel('Packing status',{exact:true})).toHaveValue('not_started');
 await page.getByLabel('Packing status',{exact:true}).selectOption('find_vinny');
 await expect(page.getByRole('status')).toHaveCount(0);
 await expect(page.getByLabel('Packing status',{exact:true})).toHaveValue('find_vinny');
 await page.getByRole('button',{name:'Add hashtag'}).click();
 await page.getByRole('dialog').getByLabel('Hashtag',{exact:true}).fill('#TESTPACK');
 await page.getByRole('dialog').getByRole('button',{name:'Save',exact:true}).click();
 await page.getByRole('checkbox',{name:/TESTPACK/}).check();
 await page.getByRole('button',{name:'Load 1 order'}).click();
 await page.getByRole('button',{name:'Edit hashtag & link'}).click();
 await page.getByRole('dialog').getByLabel('Hashtag',{exact:true}).fill('#TESTPACK2');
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
 await page.getByRole('navigation',{name:'Workspace sections'}).getByRole('button',{name:'Refunds'}).click();
 await page.locator('.pw-refund-row summary').filter({hasText:'Alyssa Tan'}).click();
 await expect(page.getByText('Old badge',{exact:true})).toBeVisible();
 await expect(page.getByText(/13\.30/).last()).toBeVisible();
 await page.getByRole('button',{name:'Move to missing items',exact:true}).click();
 await expect(page.getByText('Old badge',{exact:true})).toHaveCount(0);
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
  await page.getByRole('button',{name:new RegExp(name)}).click();
  await expect(page.getByRole('heading',{name})).toBeVisible();
  await buyerNavigation.getByRole('button',{name:'Refunds'}).click();
 };
 await page.getByRole('button',{name:/Sarah Lee/}).click();
 await expect(page.getByRole('heading',{name:'Sarah Lee'})).toBeVisible();
 expect(reads).toEqual([]);
 await buyerNavigation.getByRole('button',{name:'Refunds'}).click();
 await expect(refunds.getByText('No refund items',{exact:true})).toBeVisible();
 await refunds.getByRole('button',{name:'Add item'}).click();
 const manual=refunds.locator('fieldset').nth(0);
 await manual.getByLabel('Hashtag',{exact:true}).fill('#RETRO');
 await manual.getByLabel('Item name').fill('Vintage pin');
 await manual.getByLabel('Quantity').fill('2');
 await manual.getByLabel('Note').fill('Check the original order');
 await manual.getByLabel('Total refund cost').fill('17.50');
 await expect(manual.getByLabel('Workflow status')).toHaveValue('none');
 await manual.getByLabel('Workflow status').selectOption('vinny_to_check');
 await manual.getByLabel('Urgent').check();
 await refunds.getByRole('button',{name:'Add item'}).click();
 const linked=refunds.locator('fieldset').nth(1);
 await linked.getByText('Link purchased item',{exact:true}).click();
 await linked.getByRole('combobox',{name:'Order',exact:true}).selectOption('b1');
 await linked.getByRole('combobox',{name:'Purchased item',exact:true}).selectOption({label:'Acrylic stand · Earth · 15 cm'});
 await linked.getByLabel('Total refund cost').fill('5');
 await linked.getByLabel('Workflow status').selectOption('done');
 await refunds.getByRole('button',{name:'Save locally'}).click();
 await expect(refunds.getByRole('status')).toHaveText('Draft saved on this device');

 await page.reload();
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
 await openBuyer('Sarah Lee');
 await expect(refunds.locator('fieldset')).toHaveCount(2);
 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(refunds.getByRole('status')).toHaveText('Saved to Google Sheets');
 await expect(refunds.locator('fieldset')).toHaveCount(2);
 expect(await page.locator('body').evaluate(el=>el.scrollWidth)).toBeLessThanOrEqual(390);
 await manual.getByLabel('Total refund cost').fill('18.50');
 await refunds.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(refunds.getByRole('status')).toHaveText('Saved to Google Sheets');

 await page.getByRole('navigation',{name:'Workspace sections'}).getByRole('button',{name:'Refunds'}).click();
 const summary=page.locator('.pw-refund-row summary').filter({hasText:'Sarah Lee'});
 await expect(summary).toContainText('2 items');
 await expect(summary).toContainText('23.50');
 await summary.click();
 const overview=page.locator('.pw-refund-row').filter({hasText:'Sarah Lee'});
 await expect(overview.getByText('Vintage pin',{exact:true})).toBeVisible();
 await expect(overview.getByText('Vinny to check',{exact:true})).toBeVisible();
 await expect(overview.getByText('Urgent',{exact:true})).toBeVisible();
 await expect(overview.getByText('Done',{exact:true})).toBeVisible();
});

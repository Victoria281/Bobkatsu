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
 await page.getByLabel('Packing status for Acrylic stand').selectOption('packed');
 await page.getByRole('button',{name:'Save locally'}).click();
 await expect(page.getByRole('status')).toContainText('Draft saved on this device');
 await page.getByRole('button',{name:'Form packing message'}).click();
 await expect(page.getByRole('textbox',{name:'Message',exact:true})).toHaveValue(/#thaibookfair/);
 await page.getByRole('button',{name:'Save to Google Sheets'}).click();
 await expect(page.getByRole('status')).toContainText('Saved to Google Sheets');
 await expect(page.getByLabel('Packing status for Acrylic stand')).toHaveValue('packed');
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

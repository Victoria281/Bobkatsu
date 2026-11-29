import {test,expect} from '@playwright/test';

test('admin reconciles an item and checks both views',async({page})=>{
 const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto('/');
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
 const row=page.locator('tr').filter({has:page.getByText('Acrylic stand',{exact:true})}).first();
 await expect(row.getByRole('combobox')).toHaveValue('');
 await row.getByRole('combobox').selectOption('e1');
 await row.getByRole('button',{name:'Receive',exact:true}).click();
 await expect(page.getByRole('status').filter({hasText:'item record updated'})).toBeVisible();
 await expect(page.locator('tr').filter({has:page.getByText('Acrylic stand',{exact:true})}).first()).toContainText('2 received');
 await page.getByRole('button',{name:'All Bills',exact:true}).click();
 await page.getByRole('button',{name:'Thai Book Fair',exact:true}).click();
 const alyssa=page.locator('section.panel').filter({has:page.getByRole('heading',{name:'Alyssa Tan · 4 items',exact:true})});
 await expect(alyssa.getByText('2 received',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Collection Events',exact:true}).click();
 await page.getByRole('button',{name:'New event',exact:true}).click();
 await page.getByLabel('Event name',{exact:true}).fill('January test meetup');
 await page.getByRole('button',{name:'Save changes',exact:true}).click();
 await expect(page.getByRole('heading',{name:'January test meetup',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Dashboard',exact:true}).click();
 await page.getByRole('button',{name:'Dismiss notification'}).click();
 await page.screenshot({path:'data/qa-dashboard.png',fullPage:true});
 expect(errors).toEqual([]);
});

test('mobile navigation and protected session',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 await page.goto('/');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Dashboard'})).toBeVisible();
 await page.getByRole('button',{name:'Open navigation'}).click();
 await page.getByRole('button',{name:'Review Queue',exact:false}).first().click();
 await expect(page.getByRole('heading',{name:'Review Queue',exact:true})).toBeVisible();
});

test('mapping preview, reusable templates and media work with fixtures',async({page})=>{
 await page.goto('/');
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
 await page.getByRole('button',{name:'Media Library',exact:true}).click();
 await page.getByRole('button',{name:'Preview',exact:true}).click();
 await expect(page.getByRole('dialog').getByAltText('Acrylic stand · shared demo illustration')).toBeVisible();
});


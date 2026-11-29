import {test,expect} from '@playwright/test';

test('historical import and incremental sync run only on explicit action',async({page})=>{
 const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto('/');
 await page.getByLabel('Admin password').fill('demo-admin');
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.getByRole('button',{name:'Telegram Import',exact:true}).click();
 await expect(page.getByText('Manual sync only.',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Incremental Sync',exact:true}).click();
 await expect(page.getByRole('button',{name:'Sync all 0 imported buyers',exact:true})).toBeDisabled();
 await page.getByRole('button',{name:'Historical Import',exact:true}).click();
 await expect(page.getByRole('combobox',{name:'Historical batch size'})).toHaveValue('10');
 await page.getByRole('button',{name:'Select next 10 unimported buyers',exact:true}).click();
 await expect(page.getByText('6 selected',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Import selected 6 buyers',exact:true}).click();
 await page.getByRole('button',{name:'Import History',exact:true}).click();
 await expect(page.locator('.manual-job').first().locator('summary .badge')).toHaveText('Completed',{timeout:30000});
 await page.getByRole('button',{name:'Incremental Sync',exact:true}).click();
 await expect(page.getByRole('button',{name:'Sync all 6 imported buyers',exact:true})).toBeEnabled();
 await page.getByRole('button',{name:'Sync all 6 imported buyers',exact:true}).click();
 await page.getByRole('button',{name:'Import History',exact:true}).click();
 await expect(page.locator('.manual-job').first().locator('summary')).toContainText('Incremental');
 await expect(page.locator('.manual-job').first().locator('summary .badge')).toHaveText('Completed',{timeout:30000});
 await page.getByRole('button',{name:'Settings',exact:true}).last().click();
 await expect(page.getByRole('heading',{name:'Sync mode: Manual only',exact:true})).toBeVisible();
 await expect(page.getByText('No hourly sync, automatic discovery, live listener or scheduled spreadsheet refresh. Next scheduled run: none.',{exact:true})).toBeVisible();
 await page.screenshot({path:'data/qa-manual-sync.png',fullPage:true});
 expect(errors).toEqual([]);
});

test('discovery requires approval and remembers excluded conversations',async({page})=>{
 await page.goto('/');await page.getByLabel('Admin password').fill('demo-admin');await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.getByRole('button',{name:'Telegram Import',exact:true}).click();
 await page.getByRole('button',{name:'New Buyers',exact:true}).click();
 await page.getByRole('button',{name:'Discover conversations',exact:true}).click();
 await expect(page.getByText('New buyer · sample',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Exclude',exact:true}).click();
 await page.getByRole('button',{name:'Discover conversations',exact:true}).click();
 await expect(page.getByText('Excluded',{exact:true})).toBeVisible();
});

import {test,expect} from '@playwright/test';
const EMP='employee-ui-test-token-123456789';
test('real backend keyword search and citation preview',async({page})=>{
 await page.goto('/');
 await expect(page.getByRole('heading',{name:'Find what your company knows.'})).toBeVisible();
 await page.getByLabel('Workspace access token').fill(EMP);
 await page.getByLabel('Search company documents').fill('travel expense claims');
 await page.getByRole('button',{name:'Search',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Travel policy'}).first()).toBeVisible();
 await page.getByRole('button',{name:'Open source'}).first().click();
 await expect(page.getByText('Current source verified')).toBeVisible();
 await expect(page.getByRole('complementary',{name:'Source preview'})).toBeVisible();
 await page.getByLabel('Workspace access token').fill('different-invalid-token-12345');
 await expect(page.getByText('Current source verified')).toHaveCount(0);
 await expect(page.getByRole('heading',{name:'Travel policy'})).toHaveCount(0);
 await page.getByRole('button',{name:'Search',exact:true}).click();
 await expect(page.getByRole('alert')).toContainText('access token was rejected');
});
test('restricted search and unconfigured AI abstention',async({page})=>{
 await page.goto('/');await page.getByLabel('Workspace access token').fill(EMP);
 await page.getByLabel('Search company documents').fill('confidential quarterly forecast');
 await page.getByRole('button',{name:'Search',exact:true}).click();
 await expect(page.getByText('No matching accessible passages.')).toBeVisible();
 await expect(page.getByRole('heading',{name:'Finance operations'})).toHaveCount(0);
 await page.getByLabel('Search company documents').fill('travel expense claims');
 await page.getByRole('button',{name:'Ask AI'}).click();
 await expect(page.getByRole('heading',{name:'No verified answer'})).toBeVisible();
 await expect(page.getByText('AI answers are disabled.',{exact:false})).toBeVisible();
});
test('mobile layout and theme control',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 await page.goto('/');
 await page.getByRole('button',{name:/appearance/}).click();
 await expect(page.locator('html')).toHaveAttribute('data-theme',/dark|light/);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBeTruthy();
});

test('capture real desktop and mobile portfolio screenshots',async({page})=>{
 await page.setViewportSize({width:1440,height:1000});
 await page.emulateMedia({colorScheme:'light'});
 await page.goto('/');
 await page.getByLabel('Workspace access token').fill(EMP);
 await page.getByLabel('Search company documents').fill('travel expense claims');
 await page.getByRole('button',{name:'Search',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Travel policy'}).first()).toBeVisible();
 const mask=[page.getByLabel('Workspace access token')];
 await page.screenshot({path:'test-results/portfolio/search-light.png',fullPage:true,mask});
 await page.getByRole('button',{name:'Open source'}).first().click();
 await expect(page.getByText('Current source verified')).toBeVisible();
 await page.screenshot({path:'test-results/portfolio/source-preview.png',fullPage:true,mask});
 await page.getByRole('button',{name:'Close preview'}).click();
 await page.getByRole('button',{name:'Dark appearance'}).click();
 await expect(page.locator('html')).toHaveAttribute('data-theme','dark');
 await page.screenshot({path:'test-results/portfolio/search-dark.png',fullPage:true,mask});
 await page.setViewportSize({width:390,height:844});
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBeTruthy();
 await page.screenshot({path:'test-results/portfolio/search-mobile.png',fullPage:true,mask});
});

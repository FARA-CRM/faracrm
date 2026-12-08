const { chromium, expect } = require('@playwright/test');
(async () => {
const browser = await chromium.launch();
try {
for (const colorScheme of ['light','dark']) {
  const page = await browser.newPage({ viewport: {width:1120,height:850},colorScheme });
  await page.routeWebSocket('**/*', ws => ws.close());
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith('/fields')) return route.fulfill({ json: [] });
    return route.fulfill({ json: path === '/api/public/config/'
      ? {apps:['apps','security','language','models','activity','tasks','projects'],app_keys:['settings','activity','projects'],branding:{},version:'1.0.558'}
      : {data:[],fields:[],total:0} });
  });
  await page.addInitScript(scheme => {
    localStorage.setItem('mantine-color-scheme-value',scheme);
    localStorage.setItem('session',JSON.stringify({token:'test',user_id:{id:1,name:'Tester',is_admin:true,lang_code:'en',role_ids:[]}}));
  },colorScheme);
  const base = process.env.FARA_SECTION_ORIGIN || 'http://127.0.0.1:5180';
  await page.goto(base+'/apps');
  const sidebar = page.getByRole('navigation', { name: 'Applications' });
  const userMenu = page.getByRole('button', { name: 'User menu' });
  const designToggle = page.getByRole('menuitemcheckbox', { name: 'New design' });
  await expect(sidebar).toHaveCount(0);
  await userMenu.click();
  await expect(designToggle).toHaveAttribute('aria-checked', 'false');
  await designToggle.click();
  await expect(sidebar).toBeVisible();
  await page.getByRole('button', { name: 'Expand sidebar' }).click();
  await expect(page.getByRole('button', { name: 'Collapse sidebar' })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('button', { name: 'Collapse sidebar' })).toBeVisible();
  await page.getByRole('button', { name: 'Hide sidebar' }).click();
  await expect(sidebar).toBeHidden();
  await page.getByRole('button', { name: 'Show sidebar' }).click();
  await expect(sidebar).toBeVisible();
  const pages=page.getByRole('navigation',{name:'Section pages'});
  await expect(pages.getByRole('link',{name:'Applications'})).toHaveAttribute('aria-current','page',{timeout:10000});
  const more=pages.getByRole('button',{name:'More',exact:true});
  await expect(more).toBeVisible();
  await more.focus();
  await page.keyboard.press('Enter');
  const item=page.getByRole('menuitem').last();
  const href=await item.getAttribute('href');
  await item.click();
  await expect(page).toHaveURL(base+href);
  await expect(pages.locator('[aria-current=page]')).toBeVisible();
  for (const width of [1440,770,390]) {
    await page.setViewportSize({width,height:850});
    await page.goto(base+'/apps');
    if(width>960) {
      await expect(pages.getByRole('link',{name:'Applications'})).toBeVisible();
    } else {
      const current=page.getByRole('button',{name:'More: Applications'});
      await expect(current).toBeVisible();
      await current.click();
      await expect(page.getByRole(width<768?'dialog':'menu').getByText('Applications',{exact:true})).toBeVisible();
    }
    await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
  await page.goto(base+'/activity');
  await expect(page.getByRole('heading',{name:'Activities',exact:true})).toBeVisible();
  await expect(page.getByRole('textbox',{name:/search/i})).toBeVisible();
  await userMenu.click();
  await expect(designToggle).toHaveAttribute('aria-checked', 'true');
  await designToggle.click();
  await page.setViewportSize({ width: 1440, height: 850 });
  await expect(sidebar).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Activities', exact: true })).toHaveCount(0);
  console.log(colorScheme + ': design toggle, sidebar persistence, navigation at 1440/1120/770/390, keyboard overflow, narrow list header');
  await page.close();
}
} finally { await browser.close(); }
})().catch(err=>{console.error(err.message);process.exitCode=1;});

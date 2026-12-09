const { chromium, expect } = require('@playwright/test');
const origin = process.env.FARA_WORKSPACE_ORIGIN || 'http://127.0.0.1:5176';
const order = { id:26, name:'Order #26', date_order:'2026-12-08', partner_id:{id:5,name:'Example customer'},
  stage_id:{id:2,name:'In production'}, lead_id:{id:15,name:'Video request'},
  amount_undiscounted:4500, amount_untaxed:4500, amount_tax:0, amount_total:4500, amount_paid:2000, active:true, order_line_ids:[{id:6}] };
const related = { name:'Char', date_order:'Date', origin:'Char', notes:'Text', active:'Boolean',
  amount_paid:'Float', amount_total:'Float', amount_untaxed:'Float', amount_tax:'Float', amount_undiscounted:'Float' };
const fields = Object.fromEntries(Object.entries(related).map(([name,type]) => [name,{name,type}]));
fields.order_line_ids = {name:'order_line_ids',type:'One2many',relatedModel:'sale_line',relatedField:'sale_id'}; const chat = {id:42,name:'Example customer',chat_type:'group',section:'clients',is_internal:false,members:[],connectors:[],unread_count:0,active:true};
(async () => {
  const browser = await chromium.launch();
  try {
    for (const [width, height] of [[1440,900]]) {
      for (const scheme of ['light', 'dark']) {
        const context = await browser.newContext({viewport:{width,height},colorScheme:scheme});
        let writes = [], reads = [];
        await context.route('**/*', route => {
          const url = new URL(route.request().url());
          if (url.origin !== origin) return route.abort();
          if (!url.pathname.startsWith('/api/')) return route.continue();
          const write = route.request().method() === 'PUT';
          reads.push(url.pathname);
          if (url.pathname.startsWith('/api/auto/users/') && write) throw Error('Layout must not update remote user preferences'); if (url.pathname === '/api/public/config/') return route.fulfill({json:{
            apps:['sales','crm','chat','activity','chat_phone','payment_sales'], app_keys:['sales','crm','communication','activity','settings'],
            branding:{}, version:'1.0.558'
          }});
          if (url.pathname === '/api/auto/sales/26') {
            if (write) writes.push(route.request().postDataJSON());
            return route.fulfill({json:{data:order,fields}});
          }
          if (url.pathname === '/api/sales/26/payments') return route.fulfill({json:{
            data:{amount_paid:2000, amount_total:4500, can_manage:false, providers:[],payments:[{id:2,provider:'sbp',amount:2000,state:'paid'}]}
          }});
          if (url.pathname === '/api/records/sales/26/partner_chat') return route.fulfill({json:{partner_id:5,chat_id:42}});
          if (url.pathname === '/api/chats/42') return route.fulfill({json:{data:chat}});
          if (url.pathname === '/api/chats/42/messages') return route.fulfill({json:{data:[{id:54,body:'The draft looks good.',message_type:'text',starred:false,author:{id:5,name:'Customer',type:'partner'},attachments:[],create_datetime:'2026-12-08T10:00:00Z'}]}});
          if (url.pathname === '/api/auto/sale_line/search') return route.fulfill({json:{ data:[{id:6, product_id:{id:5,name:'Video greeting'}, product_uom_qty:1, price_unit:4500, price_total:4500, price_subtotal:4500}], total:1, fields:[{name:'product_id',type:'Many2one',relation:'products',string:'Product'}, {name:'product_uom_qty',type:'Float',string:'Quantity'}, {name:'price_unit',type:'Decimal',string:'Unit price'}, {name:'price_total',type:'Decimal',string:'Total'}] }}); if (url.pathname === '/api/auto/activity/search') return route.fulfill({json:{data:[{id:5,summary:'Review draft',state:'planned',done:false}],total:1}});
          return route.fulfill({json:{data:[],total:0,fields:[]}});
        });
        await context.routeWebSocket('**/*', socket => {
          const url = new URL(socket.url());
          if (url.searchParams.has('token') && url.pathname === '/') socket.connectToServer();
          else socket.close();
        });
        await context.addInitScript(scheme => {
          localStorage.setItem('mantine-color-scheme-value', scheme);
          localStorage.setItem('session', JSON.stringify({
            token:'visual-fixture',user_id:{id:1,name:'FARA user',is_admin:true,role_ids:[],lang_code:'en',team_ids:[]}
          }));
        },scheme);
        const page = await context.newPage();
        page.on('console', msg => {if(msg.text().includes('[app]')) console.log(msg.text().slice(0,1200));});
        const standard = () => expect(page.locator('body')).toHaveAttribute('data-layout-theme','modern');
        const workspace = () => expect(page.locator('body')).toHaveAttribute('data-layout-theme','workspace');
        const selectDesign = async (label, current) => {
          await page.getByRole('button',{name:'User menu'}).click();
          const toggle = page.getByRole('menuitemcheckbox',{name:'New design'});
          await expect(toggle).toHaveAttribute('aria-checked',String(current === 'New design'));
          await toggle.click();
        };
        await page.goto(origin + '/crm-workspace');
        await expect(page).toHaveURL(origin + '/dashboard');
        await standard();
        await page.goto(origin + '/sales/26');
        await expect(page.getByRole('tab',{name:'Order Lines'})).toBeVisible({timeout:15000});
        await expect(page.getByRole('region',{name:'Client chat',exact:true})).toHaveCount(0);
        await page.locator('input[value="Order #26"]').fill('Unsaved order draft');
        page.once('dialog', dialog => dialog.dismiss());
        await selectDesign('New design','Standard design');
        await standard();
        await expect(page.locator('input[value="Unsaved order draft"]')).toBeVisible();
        page.once('dialog', dialog => dialog.accept());
        await selectDesign('New design','Standard design');
        await workspace();
        await expect(page.getByRole('region',{name:'Client chat',exact:true})).toBeVisible();
        await expect(page.getByRole('button',{name:'Search CRM sections'})).toBeVisible();
        await expect(page.getByRole('region',{name:'Order details'}).locator('summary').filter({hasText:'Order Lines'})).toBeVisible();
        const values=await page.getByRole('region',{name:'Order details'}).locator('input').evaluateAll(elements=>elements.map(input=>input.value));
        const saveVisible=await page.getByRole('button',{name:'Save',exact:true}).isVisible();
        console.log(JSON.stringify({draftVisible:values.includes('Unsaved order draft'), originalVisible:values.includes('Order #26'),saveVisible,writes:writes.length}));
        expect(values).not.toContain('Unsaved order draft');
        expect(values).toContain('Order #26');
        expect(writes).toHaveLength(0);
        await context.close();
      }
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error.message); process.exitCode = 1; });

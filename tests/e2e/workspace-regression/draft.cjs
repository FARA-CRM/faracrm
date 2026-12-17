const { chromium, expect } = require('@playwright/test');
const origin = process.env.FARA_WORKSPACE_ORIGIN || 'http://127.0.0.1:5176';
const chats = [5, 6].map(id => ({
  id: 40 + id, name:'Conversation ' + id, chat_type:'group', is_internal:false, section:'clients',
  members:[{id, name:'Client ' + id, member_type:'partner'}, {id: 1, name: 'FARA user', member_type:'user'}],
  connectors:[], unread_count:0, active:true
}));
const models = {
  leads: [5,6].map(id => ({id:100 + id, name:'Lead for client ' + id, partner_id:id, stage_id:{id:1,name:'New'}})),
  sales: [5,6].map(id => ({id:200 + id, name:'Order for client ' + id, partner_id:id, stage_id:{id:2,name:'In progress'}})),
};
(async () => {
  const browser = await chromium.launch();
  try {
    for (const [width, height] of [[1440,900]]) {
      for (const scheme of ['light', 'dark']) {
        const context = await browser.newContext({ viewport: { width, height }, colorScheme: scheme });
        const searches = [], reads = [], writes = [];
        await context.route('**/*', route => {
          const url = new URL(route.request().url());
          if (url.origin !== origin) return route.abort();
          if (!url.pathname.startsWith('/api/')) return route.continue();
          if (url.pathname === '/api/public/config/') return route.fulfill({ json:{
            apps:['crm','chat','sales','contacts','partners'], app_keys:['crm','sales','contacts','communication','settings'],
            branding:{}, version:'1.0.558'
          }});
          if (url.pathname === '/api/chats' && url.searchParams.get('section') === 'clients') return route.fulfill({json:{ data:chats,total:2 }});
          const search = url.pathname.match(/^\/api\/auto\/(leads|sales)\/search$/);
          if (search) {
            const {filter,sort,order} = route.request().postDataJSON(); expect([sort,order]).toEqual(['id','desc']);
            searches.push([search[1], filter]);
            const byPartner = filter?.find(item => item[0] === 'partner_id');
            const data = models[search[1]].filter(record => byPartner?.[2].includes(record.partner_id));
            return route.fulfill({json:{data,total:data.length,fields:[]}});
          }
          const read = url.pathname.match(/^\/api\/auto\/(leads|sales)\/(\d+)$/);
          if (read) {
            const [_, model, id] = read;
            const data = models[model].find(row => String(row.id) === id);
            if (route.request().method() === 'PUT') {
              writes.push([model,id,route.request().postDataJSON()]);
              return route.fulfill({json:{data}});
            }
            reads.push([model,id]);
            return route.fulfill({json:{data,fields:{name:{name:'name',type:'Char'}}}});
          }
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
            token:'visual-fixture', user_id:{id:1,name:'FARA user',is_admin:true,role_ids:[],lang_code:'en',team_ids:[]}
          }));
        }, scheme);
        const page = await context.newPage();
        page.on('console', msg => {if(msg.text().includes('[app]')) console.log(msg.text().slice(0,800));});
        await page.goto(origin + '/crm-workspace?layout=workspace');
        const clients = page.getByRole('region',{name:'Clients',exact:true});
        const leads = page.getByRole('region',{name:'Leads',exact:true});
        const orders = page.getByRole('region',{name:'Orders',exact:true});
        await expect(clients.getByText('Conversation 5',{exact:true})).toBeVisible({timeout:15000});
        await clients.getByText('Conversation 5',{exact:true}).click();
        await orders.getByRole('button',{name:/Order for client 5/}).click();
        await orders.locator('input[value="Order for client 5"]').fill('Unsaved revision');
        await expect(orders.getByRole('button',{name:'Save',exact:true})).toBeVisible();
        page.once('dialog', dialog => dialog.dismiss());
        await clients.getByText('Conversation 6',{exact:true}).click();
        await expect(orders.locator('input[value="Unsaved revision"]')).toBeVisible();
        page.once('dialog', dialog => dialog.accept());
        await clients.getByText('Conversation 6',{exact:true}).click();
        await expect(orders.getByRole('button',{name:/Order for client 6/})).toBeVisible();
        await clients.getByText('Conversation 5',{exact:true}).click();
        await orders.getByRole('button',{name:/Order for client 5/}).click();
        await expect(orders.locator('input[value="Order for client 5"]')).toBeVisible();
        expect(writes).toHaveLength(0);
        console.log('Chat switch protects the unsaved order');
        await context.close();
      }
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error.message); process.exitCode = 1; });

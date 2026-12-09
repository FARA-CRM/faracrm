import { expect, test, type Page } from '@playwright/test';

const chatId = 50_001;
const channels = [
  { connector_id: 51, connector_type: 'telegram', connector_name: 'Telegram' },
  { connector_id: 52, connector_type: 'max_bot', connector_name: 'MAX' },
  { connector_id: 53, connector_type: 'telegram', connector_name: 'Telegram Support' },
] as const;

type Outgoing = {
  connector_id?: number;
  attachments?: {
    is_voice?: boolean;
    is_video_note?: boolean;
    size: number;
    upload_id: number;
  }[];
};

test.use({
  launchOptions: {
    args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'],
  },
});

async function openChat(page: Page, viewport: { width: number; height: number }) {
  await page.setViewportSize(viewport);
  const chat = {
    id: chatId, name: 'Demo multi-channel chat', section: 'clients',
    chat_type: 'group', unread_count: 0, members: [], active: true,
    is_internal: false, connectors: [], default_can_write: true,
  };
  const chatPath = new RegExp(`/chats/${chatId}$`);
  const connectorsPath = new RegExp(`/chats/${chatId}/connectors$`);
  const messagesPath = new RegExp(`/chats/${chatId}/messages(?:\\?.*)?$`);
  const messages = channels.map((channel, index) => ({
    ...channel,
    id: index + 1,
    body: `History from ${channel.connector_name}`,
    starred: false,
    author: { id: 1, name: 'Operator', type: 'user' },
    message_type: 'comment',
    create_datetime: '2026-01-15T12:05:00Z',
  }));
  const outgoing: Outgoing[] = [];
  let uploadSize = 0;
  let failNext = false;
  await page.route(/\/chats(?:\?.*)?$/, route => route.fulfill({ json: { data: [chat] } }));
  await page.route(chatPath, route => route.fulfill({ json: { data: chat } }));
  await page.route(connectorsPath, route => route.fulfill({ json: {
    data: channels,
    default_connector_id: channels[0].connector_id,
  } }));
  await page.route(messagesPath, route => {
    const request = route.request();
    if (request.method() === 'POST') {
      outgoing.push(request.postDataJSON() as Outgoing);
      const sendFailed = failNext;
      failNext = false;
      return route.fulfill({ json: {
        data: { id: 100 + outgoing.length, send_failed: sendFailed, attachments: [] },
      } });
    }
    const source = new URL(request.url()).searchParams.get('connector_id');
    return route.fulfill({ json: {
      data: source ? messages.filter(message => message.connector_id === Number(source)) : messages,
    } });
  });
  await page.route(/\/attachments\/uploads(?:\/42)?$/, route => {
    const request = route.request();
    if (request.method() === 'POST') {
      uploadSize = request.postDataJSON().size;
      return route.fulfill({ json: { id: 42, offset: 0, part_size: 524_288 } });
    }
    return route.fulfill({ json: { offset: uploadSize } });
  });

  await page.goto(`/chat?open=${chatId}`);
  if (viewport.width <= 768) {
    await page.getByText(chat.name, { exact: true }).first().click();
  }
  await expect(page.getByRole('tab', { name: /^(Все|All)$/ })).toBeVisible();
  return { outgoing, rejectNext: () => { failNext = true; } };
}

async function selectTab(page: Page, name: string) {
  await page.getByRole('tab').and(page.getByTitle(name, { exact: true })).click();
}

async function sendText(page: Page) {
  const input = page.getByPlaceholder(/введите сообщение|type a message/i);
  await input.fill('Test reply to selected bot');
  await input.press('Enter');
}

test('sources filter the timeline and choose the exact reply bot', async ({ page }, testInfo) => {
  const viewport = { width: 1280, height: 800 };
  const { outgoing } = await openChat(page, viewport);
  const all = page.getByRole('tab', { name: /^(Все|All)$/ });
  await expect(all).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByText('History from MAX', { exact: true })).toBeVisible();
  await expect(page.locator('span[title="MAX"]')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('all.png'), animations: 'disabled' });

  await selectTab(page, 'MAX');
  await expect(page.getByText('History from MAX', { exact: true })).toBeVisible();
  await expect(page.getByText('History from Telegram', { exact: true })).toHaveCount(0);
  await page.screenshot({ path: testInfo.outputPath('max.png'), animations: 'disabled' });
  await sendText(page);
  await expect.poll(() => outgoing.at(-1)?.connector_id).toBe(52);

  await selectTab(page, 'Telegram Support');
  await expect(page.getByText('History from Telegram Support', { exact: true })).toBeVisible();
  await expect(page.getByText('History from Telegram', { exact: true })).toHaveCount(0);
  await sendText(page);
  await expect.poll(() => outgoing.at(-1)?.connector_id).toBe(53);

  await all.click();
  await page.getByRole('button', { name: /(?:отправить через|send via).*Telegram/i }).click();
  await page.getByRole('menuitem', { name: /MAX/ }).click();
  await sendText(page);
  await expect.poll(() => outgoing.at(-1)?.connector_id).toBe(52);
});

test('recordings use the selected messenger and show delivery failures', async ({ page }, testInfo) => {
  const { outgoing, rejectNext } = await openChat(page, { width: 1280, height: 800 });
  for (const [channel, kind] of [['Telegram', 'voice'], ['Telegram', 'video'], ['MAX', 'video']] as const) {
    await selectTab(page, channel);
    const record = kind === 'voice'
      ? /записать голосовое|record voice/i
      : /записать видео|record video/i;
    await page.getByRole('button', { name: record }).click();
    const stop = page.getByRole('button', { name: /остановить запись|stop recording/i });
    await expect(stop).toBeVisible();
    // Give the fake device time to produce real audio samples or video frames.
    await page.waitForTimeout(650);
    await stop.click();
    await expect(page.locator(`${kind === 'voice' ? 'audio' : 'video'}[src^="blob:"]`)).toBeVisible();
    await page.screenshot({
      path: testInfo.outputPath(`${channel.toLowerCase()}-${kind}.png`),
      animations: 'disabled',
    });
    if (channel === 'MAX') rejectNext();
    const previousCount = outgoing.length;
    await page.getByRole('button', { name: /^(Отправить|Send)$/ }).click();
    await expect.poll(() => outgoing.length).toBe(previousCount + 1);
    expect(outgoing.at(-1)).toMatchObject({
      connector_id: channel === 'Telegram' ? 51 : 52,
      attachments: [{ is_voice: kind === 'voice', is_video_note: kind === 'video', upload_id: 42 }],
    });
    expect(outgoing.at(-1)?.attachments?.[0].size).toBeGreaterThan(0);
  }
  await expect(page.getByText(/не удалось отправить запись|could not send recording/i)).toBeVisible();
});

test('video distinguishes blocked camera access from a missing microphone', async ({ page }) => {
  await page.addInitScript(() => {
    const devices = navigator.mediaDevices;
    const getUserMedia = devices.getUserMedia.bind(devices);
    let requests = 0;
    devices.getUserMedia = async constraints => {
      if (++requests === 1) throw new DOMException('Permission denied', 'NotAllowedError');
      if (constraints?.audio) throw new DOMException('No microphone', 'NotFoundError');
      return getUserMedia(constraints);
    };
  });
  const { outgoing } = await openChat(page, { width: 1280, height: 800 });
  await selectTab(page, 'Telegram');
  const record = page.getByRole('button', { name: /record video|записать видео/i });
  await record.click();
  await expect(page.getByText(/allow camera and microphone access|разрешите камеру и микрофон/i)).toBeVisible();
  await record.click();
  await expect(page.getByText(/video will be recorded without sound|видео будет записано без звука/i)).toBeVisible();
  const stop = page.getByRole('button', { name: /stop recording|остановить запись/i });
  await expect(stop).toBeVisible();
  await page.waitForTimeout(650);
  await stop.click();
  await expect(page.locator('video[src^="blob:"]')).toBeVisible();
  expect(outgoing).toHaveLength(0);
});

for (const viewport of [
  { width: 360, height: 800 },
  { width: 768, height: 1024 },
  { width: 1280, height: 800 },
  { width: 1440, height: 900 },
]) {
  test(`source tabs fit at ${viewport.width}x${viewport.height}`, async ({ page }, testInfo) => {
    await openChat(page, viewport);
    await selectTab(page, 'MAX');
    await expect(page.getByRole('tablist')).toBeVisible();
    await expect(page.getByText('History from MAX', { exact: true })).toBeVisible();
    await expect(page.getByPlaceholder(/введите сообщение|type a message/i)).toBeInViewport();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(viewport.width);
    await page.screenshot({ path: testInfo.outputPath('source-tabs.png'), animations: 'disabled' });
  });
}

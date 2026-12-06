const content = document.querySelector('#content');
const notice = document.querySelector('#notice');
const workspace = document.querySelector('#workspace');
const telegram = window.Telegram?.WebApp;
const max = window.WebApp;
const launch = telegram?.initData ? { platform: 'telegram', init_data: telegram.initData }
  : max?.initData ? { platform: 'max', init_data: max.initData } : null;
const mediaUrls = new Set();

const messages = {
  MOROZ_MINI_APP_INVALID_LAUNCH: 'Откройте приёмную заново из мессенджера.',
  MOROZ_MINI_APP_UNAVAILABLE: 'Приёмная пока недоступна на этой платформе.',
  MOROZ_MINI_APP_OPEN_BOT_CHAT: 'Сначала напишите боту в личном чате и снова откройте приёмную.',
  MOROZ_MINI_APP_MATERIAL_REQUIRED: 'Приложите хотя бы одну фотографию.',
  MOROZ_MINI_APP_FILE_INVALID: 'Проверьте формат и размер файла. Максимум 8 МБ.',
  MOROZ_MINI_APP_MATERIALS_CLOSED: 'Материалы уже переданы или достигнут лимит в пять фото.',
  MOROZ_MINI_APP_PAYMENT_NOT_READY: 'Подтверждение оплаты пока недоступно.',
  MOROZ_VARIANT_ALREADY_SELECTED: 'Вариант уже подтверждён. Для изменения напишите оператору.',
  MOROZ_VARIANT_NOT_FOUND: 'Вариант больше недоступен. Обновите заявку.',
  MOROZ_MIGRATION_HOLD: 'Заказ на сверке. Напишите оператору, если нужна помощь.',
};

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function api(action, fields = {}, binary = false) {
  const reply = await fetch('/api/moroz-orders/mini-app', {
    method: 'POST', credentials: 'omit', cache: 'no-store',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...launch, action, ...fields }),
  });
  if (!reply.ok) {
    const error = await reply.json().catch(() => ({}));
    throw new Error(messages[error.detail] ?? 'Не удалось выполнить действие. Обновите заявку и повторите.');
  }
  return binary ? reply.blob() : reply.json();
}

let busy = false;

async function run(action) {
  if (busy) return;
  busy = true;
  notice.textContent = 'Загрузка…';
  workspace.setAttribute('aria-busy', 'true');
  try {
    await action();
    notice.textContent = '';
  } catch (error) {
    notice.textContent = error.message || 'Ошибка соединения.';
  } finally {
    busy = false;
    workspace.removeAttribute('aria-busy');
  }
}

function button(label, action, secondary = false) {
  const node = element('button', label, secondary ? 'secondary' : '');
  node.type = 'button';
  node.addEventListener('click', () => void run(action));
  return node;
}

function view(nodes) {
  for (const url of mediaUrls) URL.revokeObjectURL(url);
  mediaUrls.clear();
  content.replaceChildren(...nodes);
}

const cost = new Intl.NumberFormat('ru-RU', { style: 'currency', currency: 'RUB', maximumFractionDigits: 2 });

async function showOrders() {
  const { orders } = await api('list');
  view(orders.length ? orders.map(order => {
    const card = element('article', null, 'card');
    card.append(element('h2', order.story), element('p', order.status),
      button('Открыть заявку', async () => showOrder((await api('detail', { id: order.id })).order)));
    return card;
  }) : [element('p', 'Заявок пока нет. Выберите сюжет, чтобы начать.')]);
}

async function showCatalog() {
  const { catalog } = await api('catalog');
  view(catalog.length ? catalog.map(story => {
    const card = element('article', null, 'card');
    card.append(element('h2', story.name), element('p', story.description), element('p', cost.format(story.price), 'price'),
      button('Выбрать', async () => showOrder((await api('start', { story: story.code })).order)));
    return card;
  }) : [element('p', 'Сейчас нет доступных сюжетов.')]);
}

function base64(file) {
  return new Promise((resolve, reject) => {
    if (!file || file.size < 1 || file.size > 8 * 1024 * 1024) {
      reject(new Error('Выберите файл до 8 МБ.'));
      return;
    }
    const reader = new FileReader();
    reader.addEventListener('load', () => resolve(String(reader.result).split(',', 2)[1]));
    reader.addEventListener('error', () => reject(new Error('Не удалось прочитать файл.')));
    reader.readAsDataURL(file);
  });
}

function uploadControl(label, accept, order, action) {
  const wrapper = element('label', label, 'file-control');
  const input = element('input');
  input.type = 'file';
  input.accept = accept;
  input.addEventListener('change', () => void run(async () => {
    try {
      const file = await base64(input.files?.[0]);
      showOrder((await api(action, { id: order.id, file })).order);
    } finally {
      input.value = '';
    }
  }));
  wrapper.append(input);
  return wrapper;
}

async function showMedia(order, kind, controls) {
  const url = URL.createObjectURL(await api('media', { id: order.id, kind }, true));
  mediaUrls.add(url);
  if (kind === 'qr') {
    const image = element('img');
    image.src = url;
    image.alt = 'QR для оплаты заказа';
    controls.append(image);
    return;
  }
  const link = element('a', 'Сохранить MP4');
  link.href = url;
  link.download = 'pozdravlenie.mp4';
  controls.append(link);
}

async function showSupport() {
  const { messages: history } = await api('support_list');
  const threads = history.map(message => {
    const card = element('article', null, 'card');
    card.append(element('h2', message.direction === 'incoming' ? 'Вы' : 'Оператор'),
      element('p', message.text, 'support-text'));
    return card;
  });
  const form = element('form', null, 'card controls');
  const topic = element('select');
  const options = [['support', 'Вопрос в приёмную'], ['support_order', 'Вопрос по заказу'],
    ['support_custom', 'Свой сюжет'], ['support_night', 'Ночной визит'], ['support_gift', 'Подарок под ёлкой']];
  for (const [value, label] of options) {
    const option = element('option', label);
    option.value = value;
    topic.append(option);
  }
  const topicLabel = element('label', 'Тема', 'controls');
  topicLabel.append(topic);
  const text = element('textarea');
  text.required = true;
  text.maxLength = 3500;
  text.rows = 4;
  const textLabel = element('label', 'Сообщение', 'controls');
  textLabel.append(text);
  let requestId = crypto.randomUUID();
  form.addEventListener('submit', event => {
    event.preventDefault();
    if (!text.value.trim()) return;
    void run(async () => {
      await api('support', { topic: topic.value, text: text.value.trim(), request_id: requestId });
      requestId = crypto.randomUUID();
      text.value = '';
      await showSupport();
    });
  });
  const submit = element('button', 'Отправить оператору');
  submit.type = 'submit';
  form.append(topicLabel, textLabel, submit);
  view([form, ...threads]);
}

function variantControls(order, controls) {
  const section = element('section', null, 'controls');
  section.append(element('h3', 'Кадр и озвучка'));
  const selected = new Set(order.variants.filter(item => item.selected).map(item => item.kind));
  for (const item of order.variants) {
    const row = element('div', null, 'controls card');
    const label = item.kind === 'frame' ? 'Кадр' : 'Озвучка';
    row.append(element('p', `${label} №${item.id}`));
    const args = { id: order.id, kind: item.kind, item: item.id };
    row.append(button('Посмотреть вариант', async () => {
      const url = URL.createObjectURL(await api('media', args, true));
      mediaUrls.add(url);
      const preview = element(item.kind === 'frame' ? 'img' : 'audio');
      preview.src = url;
      if (item.kind === 'frame') preview.alt = `Кадр №${item.id}`;
      else preview.controls = true;
      row.append(preview);
    }, true));
    if (item.selected) row.append(element('p', 'Подтверждён'));
    else if (!selected.has(item.kind)) row.append(button('Подтвердить', async () => {
      showOrder((await api('choice', args)).order);
    }));
    section.append(row);
  }
  controls.append(section);
}


function showOrder(order) {
  const card = element('article', null, 'card');
  const controls = element('div', null, 'controls');
  card.append(element('h2', order.story), element('p', order.status));
  if (order.price > 0) card.append(element('p', cost.format(order.price), 'price'));
  if (order.accepts_materials) {
    if (order.scene_position) card.append(element('p', `Сцена ${order.scene_position} из 2`));
    controls.append(element('p', `Фото: ${order.material_count} из 5`));
    controls.append(uploadControl('Добавить фото', 'image/jpeg,image/png', order, 'input'));
    if (order.material_count) controls.append(button('Передать материалы', async () => {
      showOrder((await api('materials_done', { id: order.id })).order);
    }));
  }
  if (order.qr) controls.append(button('Показать QR', async () => showMedia(order, 'qr', controls)));
  if (order.accepts_proof) controls.append(uploadControl('Приложить чек', 'image/jpeg,image/png,application/pdf', order, 'proof'));
  if (order.variants?.length) variantControls(order, controls);
  if (order.ready) controls.append(button('Получить видео', async () => showMedia(order, 'video', controls)));
  controls.append(button('Обновить статус', async () => showOrder((await api('detail', { id: order.id })).order), true));
  card.append(controls);
  view([card]);
}

if (!launch) {
  notice.textContent = 'Откройте приёмную из личного чата с ботом в Telegram или MAX.';
} else {
  (launch.platform === 'telegram' ? telegram : max).ready?.();
  workspace.hidden = false;
  document.querySelector('#orders').addEventListener('click', () => void run(showOrders));
  document.querySelector('#catalog').addEventListener('click', () => void run(showCatalog));
  document.querySelector('#support').addEventListener('click', () => void run(showSupport));
  void run(showOrders);
}

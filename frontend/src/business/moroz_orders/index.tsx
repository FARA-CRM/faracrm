import { useState } from 'react';
import { Alert, Badge, Button, Group, Paper, Select, TextInput, Stack, Text, Title } from '@mantine/core';
import { Link } from 'react-router-dom';
import { useSelector } from 'react-redux';
import { useFormContext, useFormRecordId } from '@/components/Form/FormContext';
import { useAppInstalled } from '@/hooks/useInstalledApps';
import { useIsSystemAdmin } from '@/hooks/useIsSystemAdmin';
import { crudApi, useSearchQuery } from '@/services/api/crudApi';
import { registerExtension } from '@/shared/extensions';
import { selectCurrentSession } from '@/slices/authSlice';
import { downloadAttachment } from '@/utils/attachmentUrls';

const states = {
  story: 'Выбор сюжета',
  materials: 'Ждём материалы',
  payment: 'Ждём оплату',
  paid: 'Оплачено',
  production: 'В производстве',
  ready: 'Готово',
  delivered: 'Доставлено',
};

type Order = { id: number; sale_id: number; state: keyof typeof states; materials_ready?: boolean; from_messenger?: boolean;
  qr_state?: 'idle' | 'sending' | 'sent' | 'uncertain'; receipt_id?: number; result_id?: number; delivery_state?: string;
  circle_id?: number; circle_state?: string; is_bundle?: boolean; migration_hold?: boolean;
  migration_blockers?: string[] };
const migrationBlockers: Record<string, string> = {
  provider_inflight: 'Нужно подтвердить остановку старой генерации.',
  legacy_creative_pending: 'Нужно сверить выбранный кадр или озвучку.',
  delivery_unconfirmed: 'Нужно проверить, получил ли клиент готовый ролик.',
  payment_unreconciled: 'Нужно сверить сумму оплаты.',
  final_missing: 'Отсутствует итоговый ролик.',
  circle_missing: 'Отсутствует видеокружок.',
  receipt_missing: 'Отсутствует чек.',
  scene_1_materials_missing: 'Отсутствуют материалы первой сцены.',
  scene_2_materials_missing: 'Отсутствуют материалы второй сцены.',
  scene_1_result_missing: 'Отсутствует ролик первой сцены.',
  scene_2_result_missing: 'Отсутствует ролик второй сцены.',
};
type Scene = { id: number; position: number; story: string; active: boolean; materials_ready: boolean; result_id?: number };
type Variant = {
  id: number; kind: 'frame' | 'voice'; state: string; publication: string;
  selected: boolean; attachment_id?: number;
};

type Generation = { id: number; model: string; provider: string; generation_type: string; status: string; scene_id?: number };
const generationStates: Record<string, string> = {
  submitting: 'Передаётся', running: 'В работе', done: 'Готово',
  failed: 'Ошибка', unknown: 'Требует проверки',
};
type Command =
  | { type: 'request_payment' | 'start_production' }
  | { type: 'confirm_payment'; amount: number; reference: string };

const api = crudApi.injectEndpoints({
  endpoints: build => ({
    morozOrder: build.query<Order, number>({
      query: saleId => `/moroz-orders/by-sale/${saleId}`,
    }),
    morozPaymentQr: build.mutation<Order, { saleId: number; attachmentId: number }>({
      query: ({ saleId, attachmentId }) => ({
        url: `/moroz-orders/by-sale/${saleId}/payment-qr`, method: 'POST',
        body: { attachment_id: attachmentId },
      }),
    }),
    morozGenerations: build.query<{ data: Generation[] }, number>({
      query: saleId => `/moroz-orders/by-sale/${saleId}/generations`,
    }),
    morozScenes: build.query<{ data: Scene[] }, number>({
      query: saleId => `/moroz-orders/by-sale/${saleId}/scenes`,
    }),
    morozAssemble: build.mutation<Order, number>({
      query: saleId => ({ url: `/moroz-orders/by-sale/${saleId}/assemble`, method: 'POST' }),
    }),
    morozVariants: build.query<{ data: Variant[] }, number>({
      query: saleId => `/moroz-orders/by-sale/${saleId}/variants`,
    }),
    morozStageFrame: build.mutation<Variant, { saleId: number; generationId: number }>({
      query: ({ saleId, generationId }) => ({
        url: `/moroz-orders/by-sale/${saleId}/frames/${generationId}`, method: 'POST',
      }),
    }),
    morozPublishVariant: build.mutation<Variant, { saleId: number; variantId: number }>({
      query: ({ saleId, variantId }) => ({
        url: `/moroz-orders/by-sale/${saleId}/variants/${variantId}/publish`, method: 'POST',
      }),
    }),
    morozAcceptGeneration: build.mutation<Order, { saleId: number; generationId: number }>({
      query: ({ saleId, generationId }) => ({
        url: `/moroz-orders/by-sale/${saleId}/generations/${generationId}/accept`, method: 'POST',
      }),
    }),
    morozDeliver: build.mutation<Order, number>({
      query: saleId => ({ url: `/moroz-orders/by-sale/${saleId}/deliver`, method: 'POST' }),
    }),
    morozDeliverCircle: build.mutation<Order, number>({
      query: saleId => ({ url: `/moroz-orders/by-sale/${saleId}/deliver-circle`, method: 'POST' }),
    }),
    morozOrderCommand: build.mutation<Order, { saleId: number; body: Command }>({
      query: ({ saleId, body }) => ({
        url: `/moroz-orders/by-sale/${saleId}/commands`, method: 'POST', body,
      }),
      async onQueryStarted({ saleId }, { dispatch, queryFulfilled }) {
        try {
          const { data } = await queryFulfilled;
          dispatch(api.util.updateQueryData('morozOrder', saleId, () => data));
        } catch {
          // The mutation renders the action error.
        }
      },
    }),
  }),
});

function MorozOrderPanel() {
  const installed = useAppInstalled('moroz_orders');
  const id = useFormRecordId();
  const saleId = Number(id);
  const admin = useIsSystemAdmin();
  const roles = useSelector(selectCurrentSession)?.user_id?.role_ids ?? [];
  const operator = admin || roles.some(role => role.code === 'moroz_order_operator');
  const cashier = admin || roles.some(role => role.code === 'moroz_order_cashier');
  const query = api.useMorozOrderQuery(saleId, {
    skip: !installed || !Number.isSafeInteger(saleId) || saleId < 1 || !(operator || cashier),
    pollingInterval: 5000,
  });
  const [send, command] = api.useMorozOrderCommandMutation();
  const jobs = api.useMorozGenerationsQuery(saleId, {
    skip: !operator || !query.currentData, pollingInterval: 5000,
  });
  const variants = api.useMorozVariantsQuery(saleId, {
    skip: !operator || !query.currentData, pollingInterval: 5000,
  });
  const scenes = api.useMorozScenesQuery(saleId, {
    skip: !operator || !query.currentData?.is_bundle, pollingInterval: 5000,
  });
  const [assemble, assembly] = api.useMorozAssembleMutation();
  const [stageFrame, staging] = api.useMorozStageFrameMutation();
  const [publishVariant, publication] = api.useMorozPublishVariantMutation();
  const [accept, acceptance] = api.useMorozAcceptGenerationMutation();
  const [deliver, delivery] = api.useMorozDeliverMutation();
  const [deliverCircle, circleDelivery] = api.useMorozDeliverCircleMutation();
  const [sendQr, qrMutation] = api.useMorozPaymentQrMutation();
  const [qr, setQr] = useState<string | null>(null);
  const [reference, setReference] = useState('');
  const amount = Number(useFormContext().getValues().amount_total);
  const order = query.currentData;
  const qrSelectable = operator && order?.from_messenger && order.materials_ready &&
    (order.state === 'materials' || order.state === 'payment') && order.qr_state === 'idle';
  const files = useSearchQuery({
    model: 'attachments', fields: ['id', 'name'],
    filter: [
      ['res_model', '=', 'sales'], ['res_id', '=', saleId], ['public', '=', false],
      ['mimetype', 'in', ['image/png', 'image/jpeg']],
    ],
    limit: 50,
  }, { skip: !qrSelectable, refetchOnMountOrArgChange: true });
  if (!order) return null;
  if (order.migration_hold) return (
    <Alert color="orange" title={`Видеозаказ №${order.id} на сверке`}>
      <Stack gap="xs">
        <Text size="sm">Этап до переноса: {states[order.state]}</Text>
        {order.migration_blockers?.length
          ? order.migration_blockers.map(reason => (
            <Text size="sm" key={reason}>{migrationBlockers[reason] ?? 'Нужна дополнительная сверка заказа.'}</Text>
          ))
          : <Text size="sm">Ожидает подтверждения переключения канала администратором.</Text>}
        {order.receipt_id && (
          <Button size="xs" variant="light" onClick={() => downloadAttachment(order.receipt_id!)}>
            Открыть перенесённый чек
          </Button>
        )}
      </Stack>
    </Alert>
  );
  const qrOptions = (files.currentData?.data ?? []).map(file => ({ value: String(file.id), label: String(file.name) }));
  const proofRequired = order.from_messenger && (!order.receipt_id || order.qr_state !== 'sent');

  function run(body: Command) {
    void send({ saleId, body }).unwrap().then(() => setReference('')).catch(() => undefined);
  }

  return (
    <Paper p="sm" mb="sm" withBorder>
      <Stack gap="sm">
        <Group justify="space-between">
          <Title order={4}>Видеозаказ №{order.id}</Title>
          <Badge variant="light">{states[order.state]}</Badge>
        </Group>
        {qrSelectable && (
          <>
            <Select label="QR для оплаты" placeholder="Выберите изображение из вложений продажи"
              data={qrOptions} value={qr} onChange={setQr} searchable
              nothingFoundMessage="Загрузите QR во «Вложения» продажи" />
            <Button loading={qrMutation.isLoading} disabled={!qr || !(amount > 0) || !qrOptions.some(item => item.value === qr)}
              onClick={() => void sendQr({ saleId, attachmentId: Number(qr) }).unwrap()
                .catch(() => undefined).finally(() => query.refetch())}>
              Отправить QR клиенту · {amount} ₽
            </Button>
          </>
        )}
        {order.qr_state === 'sent' && <Text size="sm">QR отправлен в чат заказа</Text>}
        {(order.qr_state === 'sending' || order.qr_state === 'uncertain') && (
          <Alert color="orange">Отправка QR не подтверждена. Проверьте переписку. Повторная отправка заблокирована.</Alert>
        )}
        {order.receipt_id && (
          <Button variant="light" onClick={() => downloadAttachment(order.receipt_id!)}>
            Скачать чек клиента
          </Button>
        )}
        {operator && !order.from_messenger && order.state === 'materials' && (
          <Button onClick={() => run({ type: 'request_payment' })} loading={command.isLoading} disabled={!(amount > 0) || (order.from_messenger && !order.materials_ready)}>
            Перевести в «Ждём оплату»
          </Button>
        )}
        {cashier && order.state === 'payment' && (
          <>
            <Text size="sm">Сумма по продаже: {Number.isFinite(amount) ? amount : '—'}</Text>
            {proofRequired && <Text size="sm" c="dimmed">Подтверждение доступно после получения чека.</Text>}
            <TextInput
              label="Номер подтверждения платежа" value={reference} maxLength={128}
              onChange={event => setReference(event.currentTarget.value)}
            />
            <Button
              loading={command.isLoading} disabled={proofRequired || !reference.trim() || !(amount > 0)}
              onClick={() => run({ type: 'confirm_payment', amount, reference: reference.trim() })}>
              Подтвердить оплату
            </Button>
          </>
        )}
        {operator && order.state === 'paid' && (
          <Button onClick={() => run({ type: 'start_production' })} loading={command.isLoading}>
            Перевести в производство
          </Button>
        )}
        {scenes.currentData?.data.length ? (
          <Stack gap={4}>
            <Text fw={500}>Сцены комплекта</Text>
            {scenes.currentData.data.map(scene => (
              <Group key={scene.id} justify="space-between">
                <Text size="sm">Сцена {scene.position} · {scene.story}</Text>
                <Text size="sm">{scene.result_id ? 'Принята' : scene.materials_ready ? 'Материалы получены' : 'Ждём материалы'}</Text>
              </Group>
            ))}
            {order.state === 'production' && scenes.currentData.data.every(scene => scene.result_id) && (
              <Button loading={assembly.isLoading}
                onClick={() => void assemble(saleId).unwrap().catch(() => undefined).finally(() => query.refetch())}>
                Собрать общий фильм
              </Button>
            )}
          </Stack>
        ) : null}
        {jobs.currentData?.data.length ? (
          <Stack gap={4}>
            <Text fw={500}>Генерации</Text>
            {jobs.currentData.data.map(job => (
              <Group key={job.id} justify="space-between">
                <Text component={Link} to={`/video_generation/${job.id}`} size="sm">
                  #{job.id}{job.scene_id ? ` · сцена ${scenes.currentData?.data.find(scene => scene.id === job.scene_id)?.position ?? '…'}` : ''} · {job.model} · {generationStates[job.status] ?? job.status}
                </Text>
                {order.state === 'production' && operator && job.generation_type === 'image' && job.status === 'done' && (
                  <Button size="xs" variant="light" disabled={staging.isLoading}
                    onClick={() => void stageFrame({ saleId, generationId: job.id }).unwrap()
                      .catch(() => undefined).finally(() => variants.refetch())}>
                    Добавить вариант кадра
                  </Button>
                )}
                {order.state === 'production' && operator && job.generation_type === 'video' && job.status === 'done' && (
                  <Button size="xs" variant="light" disabled={acceptance.isLoading}
                    onClick={() => void accept({ saleId, generationId: job.id }).unwrap()
                      .catch(() => undefined).finally(() => query.refetch())}>
                    {job.scene_id ? 'Принять сцену' : 'Выбрать финальным'}
                  </Button>
                )}
              </Group>
            ))}
          </Stack>
        ) : null}
        {variants.currentData?.data.length ? (
          <Stack gap={4}>
            <Text fw={500}>Кадры и озвучка</Text>
            {variants.currentData.data.map(item => (
              <Group key={item.id} justify="space-between">
                <Text size="sm">
                  {item.kind === 'frame' ? 'Кадр' : 'Озвучка'} #{item.id}
                  {item.selected ? ' · Подтверждено клиентом' : item.publication === 'sent' ? ' · Отправлено клиенту' : ''}
                  {item.state === 'submitting' ? ' · Готовится' : ''}
                  {item.state === 'uncertain' || item.publication === 'uncertain' ? ' · Требует проверки' : ''}
                </Text>
                <Group gap={4}>
                  {item.attachment_id && (
                    <Button size="xs" variant="subtle" onClick={() => downloadAttachment(item.attachment_id!)}>
                      Скачать
                    </Button>
                  )}
                  {order.state === 'production' && order.from_messenger && item.state === 'ready' && item.publication === 'idle' && (
                    <Button size="xs" variant="light" disabled={publication.isLoading}
                      onClick={() => void publishVariant({ saleId, variantId: item.id }).unwrap()
                        .catch(() => undefined).finally(() => variants.refetch())}>
                      На выбор клиенту
                    </Button>
                  )}
                </Group>
              </Group>
            ))}
          </Stack>
        ) : null}
        {order.result_id && (
          <Button variant="light" onClick={() => downloadAttachment(order.result_id!)}>
            Скачать финальное видео
          </Button>
        )}
        {operator && order.from_messenger && order.state === 'ready' && order.delivery_state === 'idle' && (
          <Button loading={delivery.isLoading}
            onClick={() => void deliver(saleId).unwrap().catch(() => undefined).finally(() => query.refetch())}>
            Отправить видео клиенту
          </Button>
        )}
        {operator && order.from_messenger && order.state === 'delivered' && order.circle_state === 'idle' && (
          <Button loading={circleDelivery.isLoading}
            onClick={() => void deliverCircle(saleId).unwrap().catch(() => undefined).finally(() => query.refetch())}>
            Отправить квадратную версию
          </Button>
        )}
        {order.circle_state === 'sent' && (
          <Text size="sm">Квадратная версия отправлена</Text>
        )}
        {order.circle_id && (
          <Button variant="light" onClick={() => downloadAttachment(order.circle_id!)}>
            Скачать квадратную версию
          </Button>
        )}
        {(order.circle_state === 'sending' || order.circle_state === 'uncertain') && (
          <Alert color="orange">Отправка квадратной версии не подтверждена. Проверьте переписку.</Alert>
        )}
        {(order.delivery_state === 'sending' || order.delivery_state === 'uncertain') && (
          <Alert color="orange">Доставка видео не подтверждена. Проверьте переписку.</Alert>
        )}
        {(command.isError || qrMutation.isError || acceptance.isError || staging.isError || publication.isError || delivery.isError || circleDelivery.isError || assembly.isError) && <Alert color="red">Не удалось применить действие. Обновите продажу и проверьте её состояние.</Alert>}
      </Stack>
    </Paper>
  );
}

registerExtension('sales', MorozOrderPanel, 'before:FormTab:lines', ['amount_total']);


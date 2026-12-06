import { useState } from 'react';
import { Alert, Badge, Button, Group, Paper, Select, TextInput, Stack, Text, Title } from '@mantine/core';
import { useParams } from 'react-router-dom';
import { useSelector } from 'react-redux';
import { useFormContext } from '@/components/Form/FormContext';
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
  qr_state?: 'idle' | 'sending' | 'sent' | 'uncertain'; receipt_id?: number };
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
  const { id } = useParams();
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
        {(command.isError || qrMutation.isError) && <Alert color="red">Не удалось применить действие. Обновите продажу и проверьте её состояние.</Alert>}
      </Stack>
    </Paper>
  );
}

registerExtension('sales', MorozOrderPanel, 'before:FormTab:lines', ['amount_total']);


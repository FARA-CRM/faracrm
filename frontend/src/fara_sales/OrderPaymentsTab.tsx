import { useFormRecordId } from '@/components/Form/FormContext';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Alert, Badge, Button, CopyButton, FileButton, Group, Loader, Modal,
  Paper, Stack, Text,
} from '@mantine/core';
import { registerExtension } from '@/shared/extensions';
import { crudApi } from '@/services/api/crudApi';

type Provider = 'yookassa' | 'sbp';
type Payment = {
  id: number;
  amount: number;
  provider: Provider;
  state: 'new' | 'paid' | 'failed';
  payment_url?: string;
};
type OrderPayments = {
  amount_total: number;
  amount_paid: number;
  can_manage: boolean;
  providers: Provider[];
  payments: Payment[];
};

const api = crudApi.injectEndpoints({
  endpoints: build => ({
    orderPayments: build.query<{ data: OrderPayments }, number>({
      query: id => `/sales/${id}/payments`,
    }),
    createOrderPayment: build.mutation<
      unknown, { id: number; provider: Provider; qr_image?: string }
    >({
      query: ({ id, ...body }) => ({ url: `/sales/${id}/payments`, method: 'POST', body }),
    }),
    confirmOrderSbp: build.mutation<unknown, { id: number; paymentId: number }>({
      query: ({ id, paymentId }) => ({
        url: `/sales/${id}/payments/${paymentId}/confirm-sbp`,
        method: 'POST',
      }),
    }),
  }),
});

async function readQr(file: File): Promise<string> {
  if (file.size > 1024 * 1024) throw new Error('size');
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = reject;
    reader.onload = () => resolve(String(reader.result).split(',')[1]);
    reader.readAsDataURL(file);
  });
}

export function OrderPaymentsTab() {
  const { t, i18n } = useTranslation('sales');
  const id = useFormRecordId();
  const saleId = Number(id);
  const { currentData, isLoading, isError, refetch } = api.useOrderPaymentsQuery(saleId, {
    skip: !saleId,
  });
  const [create, { isLoading: creating }] = api.useCreateOrderPaymentMutation();
  const [confirm, { isLoading: confirming }] = api.useConfirmOrderSbpMutation();
  const [selected, setSelected] = useState<Payment>();
  const [error, setError] = useState(false);
  const formatter = new Intl.NumberFormat(i18n.language, { style: 'currency', currency: 'RUB' });

  async function createPayment(provider: Provider, file?: File) {
    setError(false);
    try {
      await create({ id: saleId, provider, qr_image: file ? await readQr(file) : undefined }).unwrap();
    } catch {
      setError(true);
    } finally {
      void refetch();
    }
  }

  if (!saleId) return <Text c="dimmed">{t('payments.saveOrder')}</Text>;
  if (isLoading) return <Loader size="sm" />;
  if (isError || !currentData) return <Alert color="red">{t('payments.loadError')}</Alert>;
  const data = currentData.data;
  const unpaid = Number(data.amount_total) > Number(data.amount_paid);
  const pending = data.payments.find(payment => payment.state === 'new');

  return (
    <Stack gap="sm">
      <Group>
        <Text fw={600}>{t('payments.paid')}: {formatter.format(data.amount_paid)}</Text>
        <Text c="dimmed">{t('payments.total')}: {formatter.format(data.amount_total)}</Text>
        {!unpaid && Number(data.amount_total) > 0 && <Badge color="green">{t('payments.states.paid')}</Badge>}
      </Group>
      {error && <Alert color="red">{t('payments.actionError')}</Alert>}
      {data.can_manage && unpaid && (!pending || !pending.payment_url) && (
        <Group>
          {data.providers.includes('yookassa') && (!pending || pending.provider === 'yookassa') && (
            <Button loading={creating} onClick={() => void createPayment('yookassa')}>
              {t('payments.link')}
            </Button>
          )}
          {data.providers.includes('sbp') && !pending && (
            <FileButton accept="image/png,image/jpeg" onChange={file => file && void createPayment('sbp', file)}>
              {props => <Button {...props} variant="light" disabled={creating}>{t('payments.upload')}</Button>}
            </FileButton>
          )}
        </Group>
      )}
      {data.payments.map(payment => (
        <Paper withBorder p="sm" key={payment.id}>
          <Group justify="space-between">
            <Group gap="xs">
              <Text fw={500}>{t(`payments.providers.${payment.provider}`)}</Text>
              <Text>{formatter.format(payment.amount)}</Text>
              <Badge color={payment.state === 'paid' ? 'green' : 'gray'}>
                {t(`payments.states.${payment.state}`)}
              </Badge>
            </Group>
            {payment.payment_url && payment.state === 'new' && (
              <Group gap="xs">
                <Button component="a" href={payment.payment_url} target="_blank" rel="noreferrer" variant="subtle">
                  {t('payments.open')}
                </Button>
                <CopyButton value={payment.payment_url}>
                  {({ copied, copy }) => (
                    <Button type="button" onClick={copy} variant="light">
                      {t(copied ? 'payments.copied' : 'payments.copy')}
                    </Button>
                  )}
                </CopyButton>
                {data.can_manage && payment.provider === 'sbp' && (
                  <Button type="button" color="green" onClick={() => setSelected(payment)}>
                    {t('payments.confirm')}
                  </Button>
                )}
              </Group>
            )}
          </Group>
        </Paper>
      ))}
      <Modal opened={!!selected} onClose={() => setSelected(undefined)} title={t('payments.confirm')}>
        <Stack>
          <Text>{t('payments.checkBank', { amount: formatter.format(selected?.amount ?? 0) })}</Text>
          <Button
            color="green"
            loading={confirming}
            onClick={async () => {
              if (!selected) return;
              try {
                await confirm({ id: saleId, paymentId: selected.id }).unwrap();
                setSelected(undefined);
                void refetch();
              } catch {
                setError(true);
                setSelected(undefined);
              }
            }}>
            {t('payments.confirm')}
          </Button>
        </Stack>
      </Modal>
    </Stack>
  );
}

registerExtension('sales', OrderPaymentsTab, 'after:FormTab:payments');

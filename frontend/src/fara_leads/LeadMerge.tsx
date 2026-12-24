import {
  Alert,
  Button,
  Group,
  Modal,
  Select,
  Stack,
  Text,
} from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';
import { crudApi } from '@/services/api/crudApi';
import type { FaraRecord } from '@/services/api/crudTypes';

type Selection = { primary: number; duplicates: number[] };
type Plan = { orders: { id: number; name: string }[] };

const request = (
  { primary, duplicates }: Selection,
  mode: 'preview' | 'confirm',
) => ({
  url: `/leads/${primary}/merge${mode === 'preview' ? '/preview' : ''}`,
  method: 'POST',
  body: { duplicate_lead_ids: duplicates },
});

const mergeApi = crudApi.injectEndpoints({
  endpoints: build => ({
    previewLeadMerge: build.mutation<Plan, Selection>({
      query: selection => request(selection, 'preview'),
    }),
    mergeLeads: build.mutation<{ primary_lead_id: number }, Selection>({
      query: selection => request(selection, 'confirm'),
      invalidatesTags: result =>
        result
          ? [
              { type: 'leads', id: 'LIST' },
              { type: 'sales', id: 'LIST' },
            ]
          : [],
    }),
  }),
});

export function LeadMerge({
  records,
  close,
}: {
  records: FaraRecord[];
  close: () => void;
}) {
  const { t } = useTranslation('leads');
  const navigate = useNavigate();
  const [primary, setPrimary] = useState<string | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [error, setError] = useState('');
  const [preview, { isLoading: checking }] =
    mergeApi.usePreviewLeadMergeMutation();
  const [merge, { isLoading: submitting }] = mergeApi.useMergeLeadsMutation();

  const selection = {
    primary: Number(primary),
    duplicates: records
      .filter(record => Number(record.id) !== Number(primary))
      .map(record => Number(record.id)),
  };
  const busy = checking || submitting;

  const handleError = (reason: unknown) => {
    const detail = (reason as { data?: { detail?: unknown } })?.data?.detail;
    setError(t(`merge.errors.${detail}`, { defaultValue: t('merge.failed') }));
    setPlan(null);
  };

  const check = async () => {
    setError('');
    try {
      setPlan(await preview(selection).unwrap());
    } catch (reason) {
      handleError(reason);
    }
  };

  const confirm = async () => {
    if (!plan) return;
    try {
      const { primary_lead_id } = await merge(selection).unwrap();
      close();
      navigate(`/leads/${primary_lead_id}`);
    } catch (reason) {
      handleError(reason);
    }
  };

  return (
    <Modal
      opened
      onClose={close}
      title={t('merge.title')}
      centered
      closeOnEscape={!busy}
      closeOnClickOutside={!busy}
      withCloseButton={!busy}>
      <Stack gap="md">
        <Select
          label={t('merge.primary')}
          value={primary}
          disabled={busy}
          data={records.map(record => ({
            value: String(record.id),
            label: `#${record.id} · ${record.name || ''}`,
          }))}
          onChange={value => {
            setPrimary(value);
            setPlan(null);
            setError('');
          }}
        />
        {error && (
          <Alert color="red" role="alert">
            {error}
          </Alert>
        )}
        {plan && (
          <Stack gap="xs">
            <Text size="sm">
              {t('merge.archive', { count: selection.duplicates.length })}
            </Text>
            <Text size="sm" fw={500}>
              {t('merge.orders', { count: plan.orders.length })}
            </Text>
            {plan.orders.map(order => (
              <Text key={order.id} size="sm">
                #{order.id} · {order.name}
              </Text>
            ))}
          </Stack>
        )}
        <Group justify="flex-end">
          <Button variant="default" disabled={busy} onClick={close}>
            {t('merge.cancel')}
          </Button>
          {plan ? (
            <Button loading={submitting} onClick={confirm}>
              {t('merge.confirm')}
            </Button>
          ) : (
            <Button disabled={!primary} loading={checking} onClick={check}>
              {t('merge.preview')}
            </Button>
          )}
        </Group>
      </Stack>
    </Modal>
  );
}

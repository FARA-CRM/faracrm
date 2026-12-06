import { useState } from 'react';
import { Alert, Button, Checkbox, Group, Modal, Select, Stack, Text } from '@mantine/core';
import { useDebouncedValue, useDisclosure } from '@mantine/hooks';
import { IconUsersGroup } from '@tabler/icons-react';
import { useIsSystemAdmin } from '@/hooks/useIsSystemAdmin';
import { useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { crudApi, useSearchQuery } from '@/services/api/crudApi';
import { useHasWorkspaceApp } from '@/hooks/useWorkspaceApps';
import { useFormContext } from '@/components/Form/FormContext';

type Pair = { target_id: number; source_id: number };
type MergePlan = {
  revision: string;
  partners: { id: number; name: string }[];
  channels: string[];
  contacts: number;
  duplicate_contacts: number;
  messages: number;
  leads: { id: number; name: string; stage: string | null }[];
  orders: { id: number; name: string; lead_id: number | null }[];
};
type MergeRequest = Pair & {
  revision: string;
  primary_lead_id: number | null;
  duplicate_lead_ids: number[];
};

const mergeApi = crudApi.injectEndpoints({
  endpoints: build => ({
    previewPartnerMerge: build.mutation<MergePlan, Pair>({
      query: body => ({ url: '/partners/merge/preview', method: 'POST', body }),
    }),
    mergePartners: build.mutation<{ partner_id: number }, MergeRequest>({
      query: body => ({ url: '/partners/merge', method: 'POST', body }),
    }),
  }),
});

export function PartnerMerge() {
  const { t } = useTranslation('partners');
  const { id } = useParams<{ id: string }>();
  const target = Number(id);
  const form = useFormContext();
  const isAdmin = useIsSystemAdmin();
  const hasCrm = useHasWorkspaceApp()('crm');
  const [opened, { open, close }] = useDisclosure(false);
  const [source, setSource] = useState<{ value: string; label: string } | null>(null);
  const [search, setSearch] = useState('');
  const [query] = useDebouncedValue(search.trim(), 250);
  const [plan, setPlan] = useState<MergePlan | null>(null);
  const [primary, setPrimary] = useState<string | null>(null);
  const [duplicates, setDuplicates] = useState<string[]>([]);
  const [error, setError] = useState('');
  const [preview, { isLoading: checking }] = mergeApi.usePreviewPartnerMergeMutation();
  const [merge, { isLoading: submitting }] = mergeApi.useMergePartnersMutation();
  const { currentData, isFetching, isError } = useSearchQuery({
    model: 'partners',
    fields: ['id', 'name'],
    filter: [['id', '!=', target], ['active', '=', true], ['name', 'ilike', query]],
    limit: 30,
  }, { skip: !opened || !!plan || !isAdmin || !hasCrm || query.length < 2 });
  if (!isAdmin || !hasCrm || !Number.isInteger(target) || target <= 0) return null;

  const options = (currentData?.data ?? [])
    .map(row => ({ value: String(row.id), label: `#${row.id} · ${row.name}` }));
  if (source && !options.some(option => option.value === source.value)) options.push(source);
  const ordersByLead = new Map<number, string[]>();
  for (const order of plan?.orders ?? []) {
    if (order.lead_id === null) continue;
    const orders = ordersByLead.get(order.lead_id) ?? [];
    orders.push(order.name || `#${order.id}`);
    ordersByLead.set(order.lead_id, orders);
  }
  const pair = { target_id: target, source_id: Number(source?.value) };
  const onError = (reason: unknown) => {
    const code = (reason as { data?: { detail?: unknown } })?.data?.detail;
    setError(typeof code === 'string' ? t(`merge.errors.${code}`, t('merge.failed')) : t('merge.failed'));
    if (code === 'PREVIEW_CHANGED') setPlan(null);
  };
  const check = async () => {
    setError('');
    if (form.isDirty()) {
      setError(t('merge.saveFirst'));
      return;
    }
    try {
      setPlan(await preview(pair).unwrap());
    } catch (reason) {
      onError(reason);
    }
  };
  const confirm = async () => {
    if (!plan) return;
    setError('');
    try {
      const result = await merge({
        ...pair, revision: plan.revision, primary_lead_id: primary ? Number(primary) : null,
        duplicate_lead_ids: primary ? duplicates.map(Number) : [],
      }).unwrap();
      window.location.assign(`/partners/${result.partner_id}`);
    } catch (reason) {
      onError(reason);
    }
  };
  const reset = () => {
    setPlan(null);
    setSource(null);
    setSearch('');
    setPrimary(null);
    setDuplicates([]);
    setError('');
    close();
  };
  return (
    <>
      <Button size="xs" variant="default" leftSection={<IconUsersGroup size={16} />} onClick={open}>
        {t('merge.title')}
      </Button>
      <Modal opened={opened} onClose={submitting ? () => {} : reset} title={t('merge.title')}
        closeOnEscape={!submitting} closeOnClickOutside={!submitting} withCloseButton={!submitting}>
        <Stack>
          <Text size="sm">{t('merge.target', { id: target })}</Text>
          {error && <Alert color="red">{error}</Alert>}
          {!plan ? (
            <Select searchable label={t('merge.source')} placeholder={t('merge.search')}
              searchValue={search} onSearchChange={setSearch} data={options}
              value={source?.value ?? null}
              onChange={value => setSource(options.find(option => option.value === value) ?? null)}
              nothingFoundMessage={isError ? t('merge.failed') : isFetching ? t('merge.loading') : t('merge.noResults')}
              filter={({ options }) => options} />
          ) : (
            <>
              <Text size="sm">{t('merge.sourceSummary', { name: plan.partners.find(p => p.id === pair.source_id)?.name })}</Text>
              <Text size="sm">{t('merge.summary', { contacts: plan.contacts, messages: plan.messages, orders: plan.orders.length })}</Text>
              {plan.duplicate_contacts > 0 && (
                <Text size="sm">{t('merge.duplicateContacts', { count: plan.duplicate_contacts })}</Text>
              )}
              {plan.channels.length > 0 && <Text size="sm">{plan.channels.map(type =>
                type === 'max_bot' ? 'MAX' : type === 'telegram' ? 'Telegram' : type,
              ).join(' · ')}</Text>}
              <Text size="sm">{t('merge.keepLeads')}</Text>
              {plan.leads.length > 0 && (
                <Stack gap="xs">
                  {plan.leads.map(lead => (
                    <Stack key={lead.id} gap={2}>
                      <Text size="sm">#{lead.id} · {lead.name}{lead.stage ? ` · ${lead.stage}` : ''}</Text>
                      {ordersByLead.has(lead.id) && (
                        <Text size="xs">{t('merge.leadOrders', { orders: ordersByLead.get(lead.id)?.join(', ') })}</Text>
                      )}
                    </Stack>
                  ))}
                </Stack>
              )}
              {plan.leads.length > 1 && (
                <Select clearable label={t('merge.primaryLead')} value={primary}
                  data={plan.leads.map(lead => ({ value: String(lead.id), label: `#${lead.id} · ${lead.name}` }))}
                  onChange={value => { setPrimary(value); setDuplicates([]); }} />
              )}
              {!!primary && (
                <Checkbox.Group label={t('merge.duplicates')} value={duplicates} onChange={setDuplicates}>
                  <Stack gap="xs" mt="xs">
                    {plan.leads.filter(lead => String(lead.id) !== primary).map(lead => (
                      <Checkbox key={lead.id} value={String(lead.id)} label={`#${lead.id} · ${lead.name}`} />
                    ))}
                  </Stack>
                </Checkbox.Group>
              )}
              <Text size="sm">{t('merge.archiveNotice')}</Text>
            </>
          )}
          <Group justify="space-between">
            <Button variant="default" disabled={submitting} onClick={reset}>{t('merge.cancel')}</Button>
            {plan ? (
              <Button loading={submitting} disabled={!!primary && !duplicates.length} onClick={confirm}>
                {t('merge.confirm')}
              </Button>
            ) : (
              <Button loading={checking} disabled={!source} onClick={check}>{t('merge.preview')}</Button>
            )}
          </Group>
        </Stack>
      </Modal>
    </>
  );
}

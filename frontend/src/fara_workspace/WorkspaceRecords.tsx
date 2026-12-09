import { lazy, Suspense, useState, type ReactNode } from 'react';
import { Alert, Box, Button, Center, Group, Loader, Pagination, ScrollArea, Text, TextInput } from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { IconSearch } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { useSearchQuery } from '@/services/api/crudApi';
import type { FaraRecord, FilterExpression, Identifier } from '@/services/api/crudTypes';
import styles from './Workspace.module.css';

export const workspaceModels = {
  leads: 'leads',
  orders: 'sales',
} as const;

type WorkspaceRecordView = keyof typeof workspaceModels;

const forms = {
  leads: lazy(() => import('@/fara_leads/Form').then(module => ({ default: module.ViewFormLeads }))),
  orders: lazy(() => import('@/fara_sales/Form').then(module => ({ default: module.ViewFormSales }))),
} as const;

const pageSize = 25;

function fieldLabel(value: unknown): string {
  if (typeof value === 'string') return value;
  if (typeof value === 'number') return String(value);
  if (value && typeof value === 'object' && 'name' in value && typeof value.name === 'string') return value.name;
  return '';
}

function displayName(record: FaraRecord): string {
  return fieldLabel(record.name) || '#' + record.id;
}

export function WorkspaceRecords({ view, partnerIds, hasChat, renderHeader }: {
  view: WorkspaceRecordView;
  partnerIds?: number[];
  hasChat: boolean;
  renderHeader: (search: ReactNode, pills: ReactNode, recordPath?: string) => ReactNode;
}) {
  const { t } = useTranslation('workspace');
  const model = workspaceModels[view];
  const RecordForm = forms[view];
  const [query, setQuery] = useState('');
  const [search] = useDebouncedValue(query.trim(), 250);
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState<Identifier>();
  const filter: FilterExpression = [];
  if (partnerIds?.length) filter.push(['partner_id', 'in', partnerIds]);
  if (search) filter.push(['name', 'ilike', search]);
  const needsPartner = partnerIds?.length === 0;
  const result = useSearchQuery({
    model,
    fields: ['id', 'name'],
    start: (page - 1) * pageSize,
    end: page * pageSize,
    sort: 'id',
    order: 'desc',
    filter: filter.length ? filter : undefined,
  }, { skip: needsPartner });

  const records = result.currentData?.data ?? [];
  const selected = records.find(record => record.id === selectedId);
  const pages = Math.ceil((result.currentData?.total ?? 0) / pageSize);

  return (
    <>
      {renderHeader(
        <TextInput className={styles.paneSearch} size="xs" value={query} disabled={needsPartner}
          onChange={event => {
            setQuery(event.currentTarget.value);
            setPage(1);
            setSelectedId(undefined);
          }}
          aria-label={t('workbench.search')} placeholder={t('workbench.searchPlaceholder')}
          leftSection={<IconSearch size={14} aria-hidden="true" />} />,
        <ScrollArea className={styles.recordStripScroll} scrollbars="x" scrollbarSize={4}>
          <Group className={styles.recordPills} gap={4} wrap="nowrap">
            {records.map(record => (
              <Button key={record.id} size="compact-sm"
                className={styles.recordPill}
                variant={selected?.id === record.id ? 'filled' : 'default'}
                title={displayName(record)} aria-pressed={selected?.id === record.id}
                onClick={() => setSelectedId(record.id)}>
                <Text component="span" size="sm" truncate>{displayName(record)}</Text>
              </Button>
            ))}
            {pages > 1 && (
              <Pagination size="xs" total={pages} value={page} siblings={0} boundaries={0}
                onChange={next => {
                  setPage(next);
                  setSelectedId(undefined);
                }} />
            )}
          </Group>
        </ScrollArea>,
        selected ? '/' + model + '/' + selected.id : undefined,
      )}
      {needsPartner ? (
        <Center className={styles.emptyPane} p="sm">
          <Text size="sm" ta="center">{t(hasChat ? 'workbench.noChatPartner' : 'workbench.chooseChat')}</Text>
        </Center>
      ) : result.isError ? (
        <Alert color="red" title={t('workbench.loadError')} m="sm">
          <Button variant="default" size="xs" onClick={result.refetch}>{t('workbench.retry')}</Button>
        </Alert>
      ) : !result.currentData && result.isFetching ? (
        <Center className={styles.emptyPane} p="md" role="status" aria-label={t('workbench.loading')}>
          <Loader size="sm" />
        </Center>
      ) : !records.length ? (
        <Center className={styles.emptyPane} p="sm">
          <Text size="sm" ta="center">{t(search ? 'workbench.noMatches' : partnerIds ? 'workbench.noRelatedRecords' : 'workbench.noRecords')}</Text>
        </Center>
      ) : selected ? (
        <Box className={styles.nativeForm}>
          <Suspense fallback={<Center p="md" role="status" aria-label={t('workbench.loading')}><Loader size="sm" /></Center>}>
            <RecordForm key={selected.id} embeddedRecordId={String(selected.id)} />
          </Suspense>
        </Box>
      ) : (
        <Center className={styles.emptyPane} p="sm"><Text size="sm">{t('workbench.selectRecord')}</Text></Center>
      )}
    </>
  );
}

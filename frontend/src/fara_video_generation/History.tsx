import { Alert, Anchor, Badge, Loader, Paper, Stack, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { Link, useParams } from 'react-router-dom';
import { List } from '@/components/List/List';
import { Field } from '@/components/List/Field';
import { AttachmentsPanel } from '@/components/Form/Panels';
import { useSearchQuery } from '@/services/api/crudApi';

const resource = 'video_generation';
const fields = ['id', 'provider', 'model', 'status', 'prompt', 'options', 'external_id', 'error', 'create_datetime'];

export function HistoryList() {
  const { t } = useTranslation('video_generation');
  return (
    <List model={resource} sort="id" order="desc" readOnly>
      <Field name="id" label="#" />
      <Field name="provider" label={t('provider')} />
      <Field name="model" label={t('model')} />
      <Field name="status" label={t('status')} render={value => t(`states.${value}`)} />
      <Field name="create_datetime" label={t('createdAt')} />
    </List>
  );
}

export function HistoryForm() {
  const { t } = useTranslation('video_generation');
  const id = Number(useParams().id);
  const query = useSearchQuery({
    model: resource, fields, limit: 1, filter: [['id', '=', id]],
  }, { skip: !Number.isInteger(id) || id <= 0, pollingInterval: 5000 });
  const record = query.currentData?.data[0];
  if (query.isLoading) return <Loader />;
  if (!record) return <Alert color="red">{t('jobUnavailable')}</Alert>;
  return (
    <Stack maw={760} p="md" gap="md">
      <Anchor component={Link} to="/video_generation">{t('menu.video_generation')}</Anchor>
      <Title order={2}>{t('openJob', { id })}</Title>
      <Badge w="fit-content" color={record.status === 'done' ? 'green' : 'gray'}>{t(`states.${record.status}`)}</Badge>
      <Paper withBorder p="md">
        <Stack gap="xs">
          <Text>{t('provider')}: {record.provider} · {record.model}</Text>
          {record.external_id && <Text size="sm">{t('externalId')}: {record.external_id}</Text>}
          <Text fw={500}>{t('prompt')}</Text>
          <Text style={{ whiteSpace: 'pre-wrap' }}>{record.prompt}</Text>
          {Object.entries(record.options ?? {}).map(([key, value]) => (
            <Text key={key} size="sm">
              {t(`parameters.${key}`, { defaultValue: key })}: {typeof value === 'boolean' ? t(value ? 'yes' : 'no') : String(value)}
            </Text>
          ))}
          {record.error && <Alert color="orange">{t(`errors.${record.error}`, { defaultValue: t('runFailed') })}</Alert>}
        </Stack>
      </Paper>
      <Title order={4}>{t('files')}</Title>
      <AttachmentsPanel key={record.status} resModel={resource} resId={id} readOnly />
    </Stack>
  );
}

import { useTranslation } from 'react-i18next';
import { useAppInstalled } from '@/hooks/useInstalledApps';
import { Navigate, useParams } from 'react-router-dom';
import { Badge, Group, Loader } from '@mantine/core';
import { Form } from '@/components/Form/Form';
import { useFormContext } from '@/components/Form/FormContext';
import { FormHeader, FormRow, FormSheet } from '@/components/Form/Layout';
import { List } from '@/components/List/List';
import { Field } from '@/components/List/Field';
import { Balances } from './Balances';
const resource = 'video_generation';

export function HistoryList() {
  const installed = useAppInstalled('video_generation');
  if (installed === undefined) return <Loader />;
  if (!installed) return <Navigate to="/apps" replace />;
  return <InstalledHistoryList />;
}

function InstalledHistoryList() {
  const { t } = useTranslation('video_generation');
  return (
    <>
    <Balances />
    <List model={resource} sort="id" order="desc" readOnly>
      <Field name="id" label="#" />
      <Field name="generation_type" label={t('generationType')} render={value => t(`generationTypes.${value}`)} />
      <Field name="provider" label={t('provider')} />
      <Field name="model" label={t('model')} />
      <Field name="status" label={t('status')} render={value => t(`states.${value}`)} />
      <Field name="create_datetime" label={t('createdAt')} />
    </List>
    </>
  );
}

function GenerationStatus() {
  const { t } = useTranslation('video_generation');
  const { status, generation_type: type } = useFormContext().getValues();
  const color = status === 'done' ? 'green' : status === 'failed' ? 'red' : status === 'unknown' ? 'orange' : 'blue';
  return (
    <Group gap="xs">
      <Badge variant="light">{t(`generationTypes.${type}`)}</Badge>
      <Badge color={color}>{t(`states.${status}`)}</Badge>
    </Group>
  );
}

export function HistoryForm() {
  const installed = useAppInstalled('video_generation');
  if (installed === undefined) return <Loader />;
  if (!installed) return <Navigate to="/apps" replace />;
  return <InstalledHistoryForm />;
}

function InstalledHistoryForm() {
  const { id } = useParams();
  const { t } = useTranslation('video_generation');
  if (!id) return <Navigate to="/video_generation" replace />;

  return (
    <Form model={resource} pollingInterval={5000}>
      <FormHeader title={t('openJob', { id })} subtitle={<GenerationStatus />}>
        <FormRow cols={2}>
          <Field name="generation_type" label={t('generationType')} style={{ display: 'none' }} readOnly />
          <Field name="status" label={t('status')} style={{ display: 'none' }} readOnly />
          <Field name="provider" label={t('provider')} readOnly />
          <Field name="model" label={t('model')} readOnly />
        </FormRow>
      </FormHeader>
      <FormSheet>
        <FormRow cols={2}>
          <Field name="external_id" label={t('externalId')} readOnly />
          <Field name="create_datetime" label={t('createdAt')} readOnly />
        </FormRow>
        <Field name="prompt" label={t('prompt')} readOnly />
        <Field name="options" label={t('generationOptions')} readOnly />
        <Field name="error" label={t('generationError')} readOnly />
      </FormSheet>
    </Form>
  );
}

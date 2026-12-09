import { Alert, Anchor, Button, FileInput, Group, Loader, Paper, Select, Stack, Text, Textarea, Title } from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSelector } from 'react-redux';
import { Link } from 'react-router-dom';
import { useIsSystemAdmin } from '@/hooks/useIsSystemAdmin';
import { selectCurrentSession } from '@/slices/authSlice';
import { useStartVideoGenerationMutation, useVideoCatalogQuery, type VideoScalar } from './api';

const maxFrameSize = 8 * 1024 * 1024;
const modelKey = (provider: string, model: string) => JSON.stringify([provider, model]);

function readFrame(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',', 2)[1]);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

export default function Creator() {
  const { t } = useTranslation('video_generation');
  const admin = useIsSystemAdmin();
  const user = useSelector(selectCurrentSession)?.user_id;
  const canRun = admin || (user?.role_ids ?? []).some(role => role.code === 'video_generation_operator');
  const catalog = useVideoCatalogQuery(undefined, { skip: !canRun, refetchOnMountOrArgChange: true });
  const [submit] = useStartVideoGenerationMutation();
  const [selection, setSelection] = useState<string | null>(null);
  const [input, setInput] = useState('text');
  const [prompt, setPrompt] = useState('');
  const [frame, setFrame] = useState<File | null>(null);
  const [options, setOptions] = useState<Record<string, VideoScalar>>({});
  const [requestId, setRequestId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [receipt, setReceipt] = useState<{ id: number; status: string } | null>(null);
  const connectors = catalog.data?.connectors ?? [];
  const choices = connectors.flatMap(connector => connector.models.map(model => ({
    value: modelKey(connector.id, model.id),
    label: `${connector.label} · ${model.label}`,
    disabled: !connector.configured,
    connector,
    model,
  })));
  const configured = choices.filter(choice => !choice.disabled);
  const active = configured.find(choice => choice.value === selection) ?? configured[0];
  const mode = active?.model.inputs.includes(input) ? input : active?.model.inputs[0];
  const parameters = active?.model.parameters.filter(parameter => parameter.inputs.includes(mode ?? '')) ?? [];

  const reset = () => { setRequestId(null); setReceipt(null); setError(''); };
  const label = (value: VideoScalar) => typeof value === 'boolean' ? t(value ? 'yes' : 'no') : String(value);

  const start = async () => {
    if (!active || busy || receipt || !prompt.trim() || (mode === 'image' && !frame)) return;
    if (mode === 'image' && frame && frame.size > maxFrameSize) {
      setError(t('invalidFrame'));
      return;
    }
    setBusy(true);
    setError('');
    try {
      const id = requestId ?? crypto.randomUUID();
      setRequestId(id);
      setReceipt(await submit({
        request_id: id,
        provider: active.connector.id,
        model: active.model.id,
        prompt: prompt.trim(),
        frame_base64: mode === 'image' && frame ? await readFrame(frame) : undefined,
        options: Object.fromEntries(parameters.map(parameter => [
          parameter.key, options[parameter.key] ?? parameter.default,
        ])),
      }).unwrap());
    } catch (reason) {
      const code = (reason as { data?: { detail?: string } })?.data?.detail;
      setError(t(code === 'INVALID_VIDEO_OPTIONS' ? 'invalidOptions' : 'runFailed'));
    } finally {
      setBusy(false);
    }
  };

  if (!canRun) return <Alert color="red">{t('accessDenied')}</Alert>;
  if (catalog.isLoading) return <Loader />;
  if (catalog.isError) return <Alert color="red">{t('unavailable')}</Alert>;
  return (
    <Stack maw={760} p="md" gap="lg">
      <Title order={2}>{t('creator')}</Title>
      <Group>
        <Anchor component={Link} to="/video_generation">{t('menu.video_generation')}</Anchor>
        {admin && connectors.map(connector => (
          <Anchor key={connector.id} component={Link} to={connector.settings_path}>
            {t('connection', { name: connector.label })}
          </Anchor>
        ))}
      </Group>
      {catalog.data?.rehearsal && <Alert color="blue">{t('rehearsal')}</Alert>}
      {!configured.length && <Alert>{t('noConfiguredConnectors')}</Alert>}
      {active && <Paper withBorder p="md">
        <Stack gap="sm">
          <Select label={t('model')} value={active.value} data={choices.map(({ value, label, disabled }) => ({ value, label, disabled }))}
            allowDeselect={false} disabled={busy} onChange={value => {
              setSelection(value); setOptions({}); setInput('text'); setFrame(null); reset();
            }} />
          <Select label={t('inputMode')} value={mode} data={active.model.inputs.map(value => ({
            value, label: t(`inputModes.${value}`),
          }))} allowDeselect={false} disabled={busy} onChange={value => {
            if (value) { setInput(value); setOptions({}); setFrame(null); reset(); }
          }} />
          <Textarea label={t('prompt')} value={prompt} required maxLength={2000}
            autosize minRows={3} disabled={busy} onChange={event => { setPrompt(event.currentTarget.value); reset(); }} />
          {mode === 'image' && <FileInput label={t('frame')} accept="image/png,image/jpeg"
            description={t('requiredFrameHelp')} value={frame} required clearable disabled={busy}
            onChange={file => { setFrame(file); reset(); }} />}
          {parameters.map(parameter => <Select key={parameter.key}
            label={t(`parameters.${parameter.key}`, { defaultValue: parameter.key })}
            value={String(options[parameter.key] ?? parameter.default)}
            data={parameter.choices.map(value => ({ value: String(value), label: label(value) }))}
            disabled={busy} allowDeselect={false} onChange={value => {
              const next = parameter.choices.find(choice => String(choice) === value);
              if (next !== undefined) { setOptions(previous => ({ ...previous, [parameter.key]: next })); reset(); }
            }} />)}
          {!catalog.data?.rehearsal && <Text size="sm" c="dimmed">{t('billable')}</Text>}
          <Group>
            <Button loading={busy} disabled={!prompt.trim() || !!receipt || (mode === 'image' && !frame)}
              onClick={start}>{t('start')}</Button>
          </Group>
          {error && <Alert color="red" role="alert">{error}</Alert>}
          {receipt && <Alert color={receipt.status === 'unknown' ? 'orange' : 'green'}>
            <Stack gap="xs">
              <Text size="sm">{t(receipt.status === 'unknown' ? 'unconfirmed' : 'started')}</Text>
              <Anchor component={Link} to={`/video_generation/${receipt.id}`}>{t('openJob', { id: receipt.id })}</Anchor>
            </Stack>
          </Alert>}
        </Stack>
      </Paper>}
    </Stack>
  );
}

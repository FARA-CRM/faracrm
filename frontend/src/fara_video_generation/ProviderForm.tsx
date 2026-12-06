import { useState } from 'react';
import { Alert, Anchor, Button, FileInput, Group, Loader, Paper, PasswordInput, Stack, Text, Textarea, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { useSelector } from 'react-redux';
import { useIsSystemAdmin } from '@/hooks/useIsSystemAdmin';
import { selectCurrentSession } from '@/slices/authSlice';
import {
  useCheckVideoProviderMutation, useSetVideoConfigurationMutation, useStartVideoGenerationMutation,
  useVideoConfigurationQuery, type VideoProvider,
} from './api';

const maxFrameSize = 8 * 1024 * 1024;
const providers = { minimax: { name: 'MiniMax', model: 'MiniMax-H3' }, kling: { name: 'Kling', model: 'Kling 3.0' } };

function readFrame(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',', 2)[1]);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

export function ProviderForm({ provider }: { provider: VideoProvider }) {
  const { t } = useTranslation('video_generation');
  const admin = useIsSystemAdmin();
  const session = useSelector(selectCurrentSession);
  const canRun = admin || (session?.user_id?.role_ids ?? []).some(role => role.code === 'video_generation_operator');
  const config = useVideoConfigurationQuery(provider, { skip: !canRun });
  const [save, saving] = useSetVideoConfigurationMutation();
  const [check, checking] = useCheckVideoProviderMutation();
  const [run, running] = useStartVideoGenerationMutation();
  const [key, setKey] = useState('');
  const [secret, setSecret] = useState('');
  const [prompt, setPrompt] = useState('');
  const [frame, setFrame] = useState<File | null>(null);
  const [requestId, setRequestId] = useState<string | null>(null);
  const [preparing, setPreparing] = useState(false);
  const [notice, setNotice] = useState<{ code: string; error?: boolean } | null>(null);
  const [receipt, setReceipt] = useState<{ id: number; status: string } | null>(null);

  if (!canRun) return <Alert color="red">{t('accessDenied')}</Alert>;
  if (config.isLoading) return <Loader />;
  if (config.isError) return <Alert color="red">{t('unavailable')}</Alert>;
  const metadata = providers[provider];
  const busy = preparing || saving.isLoading || checking.isLoading || running.isLoading;

  const saveCredentials = async () => {
    setNotice(null);
    try {
      await save({ provider, credentials: provider === 'minimax'
        ? { api_key: key.trim() }
        : { access_key: key.trim(), secret_key: secret.trim() },
      }).unwrap();
      setKey('');
      setSecret('');
      await config.refetch();
      setNotice({ code: 'saved' });
    } catch {
      setNotice({ code: 'saveFailed', error: true });
    }
  };

  const testConnection = async () => {
    setNotice(null);
    try {
      await check(provider).unwrap();
      setNotice({ code: 'connected' });
    } catch {
      setNotice({ code: 'checkFailed', error: true });
    }
  };

  const start = async () => {
    if (frame && frame.size > maxFrameSize) {
      setNotice({ code: 'invalidFrame', error: true });
      return;
    }
    setPreparing(true);
    setNotice(null);
    setReceipt(null);
    try {
      const id = requestId ?? crypto.randomUUID();
      setRequestId(id);
      const result = await run({ provider, body: {
        request_id: id, prompt: prompt.trim(), frame_base64: frame ? await readFrame(frame) : undefined,
      } }).unwrap();
      setReceipt(result);
    } catch {
      setNotice({ code: 'runFailed', error: true });
    } finally {
      setPreparing(false);
    }
  };

  const reset = () => {
    setReceipt(null);
    setRequestId(null);
    setNotice(null);
  };

  return (
    <Stack maw={760} p="md" gap="lg">
      <Title order={2}>{metadata.name}</Title>
      {config.data?.rehearsal && <Alert color="blue">{t('rehearsal')}</Alert>}
      {admin && (
        <Paper withBorder p="md">
          <Stack gap="sm">
            <Title order={4}>{t('credentials')}</Title>
            <Text size="sm">{t(config.data?.configured ? 'configured' : 'notConfigured')}</Text>
            <PasswordInput autoComplete="new-password" label={t(provider === 'minimax' ? 'apiKey' : 'accessKey')}
              value={key} onChange={event => setKey(event.currentTarget.value)} />
            {provider === 'kling' && (
              <PasswordInput autoComplete="new-password" label={t('secretKey')}
                value={secret} onChange={event => setSecret(event.currentTarget.value)} />
            )}
            <Group><Button variant="default" disabled={busy || !key.trim() || (provider === 'kling' && !secret.trim())}
              loading={saving.isLoading} onClick={saveCredentials}>{t('save')}</Button></Group>
          </Stack>
        </Paper>
      )}
      <Paper withBorder p="md">
        <Stack gap="sm">
          <Title order={4}>{t('test')}</Title>
          <Text size="sm">{t('model')}: {metadata.model}</Text>
          <Textarea label={t('prompt')} value={prompt} required maxLength={2000}
            autosize minRows={3} disabled={busy} onChange={event => { setPrompt(event.currentTarget.value); reset(); }} />
          <FileInput label={t('frame')} accept="image/png,image/jpeg" description={t('frameHelp')} value={frame}
            clearable disabled={busy} onChange={file => { setFrame(file); reset(); }} />
          {!config.data?.rehearsal && <Text size="sm" c="dimmed">{t('billable')}</Text>}
          <Group>
            <Button variant="default" disabled={busy || !config.data?.configured}
              loading={checking.isLoading} onClick={testConnection}>{t('check')}</Button>
            <Button disabled={busy || !config.data?.configured || !prompt.trim() || !!receipt}
              loading={preparing} onClick={start}>{t('start')}</Button>
          </Group>
          {notice && <Alert color={notice.error ? 'red' : 'green'} role="status">{t(notice.code)}</Alert>}
          {receipt && (
            <Alert color={receipt.status === 'unknown' ? 'orange' : 'green'}>
              <Stack gap="xs">
                <Text size="sm">{t(receipt.status === 'unknown' ? 'unconfirmed' : 'started')}</Text>
                <Anchor component={Link} to={`/video_generation/${receipt.id}`}>{t('openJob', { id: receipt.id })}</Anchor>
              </Stack>
            </Alert>
          )}
        </Stack>
      </Paper>
      <Anchor component={Link} to="/video_generation">{t('menu.video_generation')}</Anchor>
    </Stack>
  );
}

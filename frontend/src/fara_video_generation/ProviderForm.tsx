import { useState } from 'react';
import { Alert, Anchor, Button, Group, Loader, Paper, PasswordInput, Stack, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { useSelector } from 'react-redux';
import { useIsSystemAdmin } from '@/hooks/useIsSystemAdmin';
import { selectCurrentSession } from '@/slices/authSlice';
import {
  useCheckVideoProviderMutation, useSetVideoConfigurationMutation,
  useVideoConfigurationQuery, type VideoProvider,
} from './api';

const providers = { minimax: 'MiniMax', kling: 'Kling' };

export function ProviderForm({ provider }: { provider: VideoProvider }) {
  const { t } = useTranslation('video_generation');
  const admin = useIsSystemAdmin();
  const session = useSelector(selectCurrentSession);
  const canRun = admin || (session?.user_id?.role_ids ?? []).some(role => role.code === 'video_generation_operator');
  const config = useVideoConfigurationQuery(provider, { skip: !canRun });
  const [save, saving] = useSetVideoConfigurationMutation();
  const [check, checking] = useCheckVideoProviderMutation();
  const [key, setKey] = useState('');
  const [secret, setSecret] = useState('');
  const [notice, setNotice] = useState<{ code: string; error?: boolean } | null>(null);

  if (!canRun) return <Alert color="red">{t('accessDenied')}</Alert>;
  if (config.isLoading) return <Loader />;
  if (config.isError) return <Alert color="red">{t('unavailable')}</Alert>;
  const metadata = providers[provider];
  const busy = saving.isLoading || checking.isLoading;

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

  return (
    <Stack maw={760} p="md" gap="lg">
      <Title order={2}>{metadata}</Title>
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
          <Group>
            <Button variant="default" disabled={busy || !config.data?.configured}
              loading={checking.isLoading} onClick={testConnection}>{t('check')}</Button>
          </Group>
          {notice && <Alert color={notice.error ? 'red' : 'green'} role="status">{t(notice.code)}</Alert>}
        </Stack>
      </Paper>
      <Anchor component={Link} to="/neurocreator">{t('creator')}</Anchor>
    </Stack>
  );
}

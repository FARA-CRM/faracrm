import { Alert, Button, Group, Paper, SimpleGrid, Stack, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { useSelector } from 'react-redux';
import { useAppInstalled } from '@/hooks/useInstalledApps';
import { useIsSystemAdmin } from '@/hooks/useIsSystemAdmin';
import { selectCurrentSession } from '@/slices/authSlice';
import { useVideoBalanceQuery, type VideoProvider } from './api';

function ProviderBalance({ provider }: { provider: VideoProvider }) {
  const { t, i18n } = useTranslation('video_generation');
  const { currentData, isFetching, isError, refetch } = useVideoBalanceQuery(provider, {
    refetchOnMountOrArgChange: 60,
  });
  const format = new Intl.NumberFormat(i18n.resolvedLanguage, { maximumFractionDigits: 4 });
  return (
    <Paper withBorder p="md" radius="md">
      <Stack gap="xs">
        <Group justify="space-between">
          <Title order={4}>{t(`menu.${provider}`)}</Title>
          <Button size="compact-sm" variant="subtle" loading={isFetching} onClick={() => refetch()}>
            {t('refreshBalance')}
          </Button>
        </Group>
        {currentData?.rehearsal && <Text size="xs" c="dimmed">{t('rehearsalBalance')}</Text>}
        {isError ? <Alert color="orange">{t('balanceUnavailable')}</Alert> :
          currentData && (!currentData.configured ? <Text size="sm">{t('notConfigured')}</Text> :
            !currentData.items.length ? <Text size="sm">{t('noBalanceItems')}</Text> :
              currentData.items.map((item, index) => (
                <Group justify="space-between" key={`${item.key ?? item.label}:${item.period}:${index}`}>
                  <Text size="sm">
                    {item.key ? t(`balanceItems.${item.key}`) : item.label}
                    {item.period && ` · ${t(`balanceItems.${item.period}`)}`}
                  </Text>
                  <Text fw={600} size="sm">
                    {format.format(item.remaining)}
                    {item.total != null && ` / ${format.format(item.total)}`}
                    {item.unit && ` ${item.unit === 'units' ? t('balanceItems.units') : item.unit}`}
                  </Text>
                </Group>
              )))}
      </Stack>
    </Paper>
  );
}

export function Balances() {
  const { t } = useTranslation('video_generation');
  const admin = useIsSystemAdmin();
  const user = useSelector(selectCurrentSession)?.user_id;
  const minimaxInstalled = useAppInstalled('video_minimax');
  const klingInstalled = useAppInstalled('video_kling');
  if (!minimaxInstalled && !klingInstalled) return null;
  if (!admin && !user?.role_ids?.some(role => role.code === 'video_generation_operator')) return null;
  return (
    <Stack gap="xs" px="md" py="sm">
      <Title order={3}>{t('balances')}</Title>
      <SimpleGrid cols={{ base: 1, sm: 2 }}>
        {minimaxInstalled && <ProviderBalance provider="minimax" />}
        {klingInstalled && <ProviderBalance provider="kling" />}
      </SimpleGrid>
    </Stack>
  );
}

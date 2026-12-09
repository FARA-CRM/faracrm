import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  Alert, Avatar, Badge, Button, Card, FileButton, Group, Loader,
  SimpleGrid, Stack, Tabs, Text, Textarea, Title,
} from '@mantine/core';
import {
  useChangeBotAvatarMutation,
  useChangeBotDescriptionMutation,
  useCheckBotProfileMutation,
  useGetBotActivityQuery,
  useGetBotContactsQuery,
  useListChatBotsQuery,
  type BotConnector,
} from '@/services/api/chatBots';
import { connectorIcon } from './connectorMeta';

function botChatUrl(botId: number, chatId?: number) {
  const params = new URLSearchParams({ bot: String(botId) });
  if (chatId) params.set('open', String(chatId));
  return `/chat?${params}`;
}

function BotContacts({ botId }: { botId: number }) {
  const { t } = useTranslation('chat');
  const [offset, setOffset] = useState(0);
  const { currentData, isError, isFetching } = useGetBotContactsQuery({ id: botId, offset });
  if (isError) return <Alert color="red">{t('bots.requestFailed')}</Alert>;
  if (isFetching && !currentData) return <Loader size="sm" />;
  return (
    <Stack gap="xs" align="flex-start">
      {currentData?.data.length === 0 && <Text c="dimmed">{t('bots.noContacts')}</Text>}
      {currentData?.data.map(contact => (
        <Button key={contact.id} variant="subtle" component={Link} to={botChatUrl(botId, contact.chat_id)}>
          {contact.name}
        </Button>
      ))}
      <Group>
        <Button variant="light" disabled={offset === 0} onClick={() => setOffset(offset - 25)}>
          {t('bots.previous')}
        </Button>
        <Button variant="light" disabled={!currentData?.has_next} onClick={() => setOffset(offset + 25)}>
          {t('bots.next')}
        </Button>
      </Group>
    </Stack>
  );
}

function BotDetails({ bot }: { bot: BotConnector }) {
  const { t } = useTranslation('chat');
  const [check, { data, isLoading: checking }] = useCheckBotProfileMutation();
  const [saveDescription, { isLoading: saving }] = useChangeBotDescriptionMutation();
  const [saveAvatar, { isLoading: uploading }] = useChangeBotAvatarMutation();
  const { data: activity, isFetching, isError, refetch } = useGetBotActivityQuery(bot.id);
  const [description, setDescription] = useState('');
  const [error, setError] = useState(false);
  const profile = data?.data;
  const stats = activity?.data;
  const receiveMode = bot.type === 'telegram'
    ? (bot.telegram_receive_mode ?? 'webhook')
    : undefined;
  const canEdit = bot.type === 'telegram' && profile?.status === 'connected';
  const avatar = profile?.avatar_url;
  const avatarSrc = avatar?.startsWith('https://') || avatar?.startsWith('data:image/jpeg;base64,')
    ? avatar
    : undefined;

  async function checkProfile() {
    setError(false);
    try {
      const result = await check(bot.id).unwrap();
      setDescription(result.data.description ?? '');
    } catch {
      setError(true);
    }
  }

  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Group>
          <Avatar src={avatarSrc}>
            {connectorIcon(bot.type, 22)}
          </Avatar>
          <div>
            <Title order={2}>{profile?.name || bot.name}</Title>
            <Text size="sm" c="dimmed">
              {[profile?.username && `@${profile.username}`, profile?.account_id || bot.external_account_id]
                .filter(Boolean).join(' · ')}
            </Text>
          </div>
          <Badge color={bot.active ? 'blue' : 'gray'}>
            {t(bot.active ? 'bots.enabled' : 'bots.disabled')}
          </Badge>
          {receiveMode && <Badge variant="light">{t(`connector.telegram.receiveModes.${receiveMode}`)}</Badge>}
        </Group>
        <Group>
          <Button component={Link} to={botChatUrl(bot.id)}>{t('bots.dialogs')}</Button>
          <Button variant="light" component={Link} to={`/chat_connector/${bot.id}`}>
            {t('bots.connection')}
          </Button>
        </Group>
      </Group>
      {error && <Alert color="red">{t('bots.requestFailed')}</Alert>}
      <Tabs defaultValue="profile" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="profile">{t('bots.profile')}</Tabs.Tab>
          <Tabs.Tab value="contacts">{t('bots.contacts')}</Tabs.Tab>
          <Tabs.Tab value="stats">{t('bots.activity')}</Tabs.Tab>
          <Tabs.Tab value="delivery">{t('bots.delivery')}</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="profile" pt="md">
          <Stack align="flex-start">
            <Group>
              <Button variant="light" onClick={checkProfile} loading={checking} disabled={saving || uploading}>
                {t('bots.verify')}
              </Button>
              {profile && (
                <Badge color={profile.status === 'connected' ? 'green' : 'gray'}>
                  {t(`bots.${profile.status}`)}
                </Badge>
              )}
              {receiveMode !== 'external_polling' && (
                <Text size="sm">{t('connector.fields.webhookState')}: {bot.webhook_state || '—'}</Text>
              )}
            </Group>
            {canEdit ? (
              <>
                <Textarea
                  label={t('bots.description')}
                  value={description}
                  disabled={saving || checking}
                  maxLength={512}
                  onChange={event => setDescription(event.currentTarget.value)}
                  w="100%"
                  maw={520}
                />
                <Group>
                  <Button
                    loading={saving}
                    disabled={checking || uploading || description === (profile.description ?? '')}
                    onClick={async () => {
                      setError(false);
                      try {
                        await saveDescription({ id: bot.id, description }).unwrap();
                        await checkProfile();
                      } catch { setError(true); }
                    }}>
                    {t('bots.save')}
                  </Button>
                  <FileButton
                    accept="image/jpeg"
                    onChange={async photo => {
                      if (!photo) return;
                      setError(false);
                      try {
                        await saveAvatar({ id: bot.id, photo }).unwrap();
                        await checkProfile();
                      } catch { setError(true); }
                    }}>
                    {props => (
                      <Button {...props} variant="light" loading={uploading} disabled={checking || saving}>
                        {t('bots.avatar')}
                      </Button>
                    )}
                  </FileButton>
                </Group>
              </>
            ) : profile?.description && <Text>{profile.description}</Text>}
            {bot.type !== 'telegram' && (
              <Button component="a" href="https://dev.max.ru/help/chatbots/" target="_blank" rel="noreferrer" variant="subtle">
                {t('bots.maxProfile')}
              </Button>
            )}
          </Stack>
        </Tabs.Panel>
        <Tabs.Panel value="contacts" pt="md">
          <BotContacts botId={bot.id} />
        </Tabs.Panel>
        <Tabs.Panel value="stats" pt="md">
          {isError && <Alert color="red">{t('bots.requestFailed')}</Alert>}
          {stats && (
            <Stack>
              <SimpleGrid cols={{ base: 2, sm: 4 }}>
                {(['dialogs', 'incoming', 'outgoing', 'failed'] as const).map(metric => (
                  <Card key={metric} withBorder>
                    <Text c="dimmed" size="sm">{t(`bots.${metric}`)}</Text>
                    <Text fw={700} size="xl">{stats[metric].toLocaleString()}</Text>
                  </Card>
                ))}
              </SimpleGrid>
              {stats.last_message_at && (
                <Text size="sm">{t('bots.lastMessage')}: {new Date(stats.last_message_at).toLocaleString()}</Text>
              )}
            </Stack>
          )}
          <Button mt="md" variant="light" loading={isFetching} onClick={refetch}>{t('bots.refresh')}</Button>
        </Tabs.Panel>
        <Tabs.Panel value="delivery" pt="md">
          {isError && <Alert color="red">{t('bots.requestFailed')}</Alert>}
          {isFetching && !stats && <Loader size="sm" />}
          {stats?.errors.length === 0 && <Text c="dimmed">{t('bots.noErrors')}</Text>}
          <Stack gap="xs">
            {stats?.errors.map(message => (
              <Group key={message.id} justify="space-between">
                <Button variant="subtle" component={Link} to={botChatUrl(bot.id, message.chat_id)}>
                  {message.chat_name || `#${message.chat_id}`}
                </Button>
                <Text size="sm" c="dimmed">{new Date(message.create_datetime).toLocaleString()}</Text>
              </Group>
            ))}
          </Stack>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}

export default function ChatBotsPage() {
  const { t } = useTranslation('chat');
  const { data, isFetching, isError } = useListChatBotsQuery(undefined, { refetchOnMountOrArgChange: true });
  const [params, setParams] = useSearchParams();
  const bots = data?.data ?? [];
  const selected = bots.find(bot => String(bot.id) === params.get('id')) ?? bots[0];

  return (
    <Stack p="md" gap="lg" maw={1200} mx="auto">
      <Group justify="space-between">
        <Title order={1}>{t('menu.bots')}</Title>
        <Button component={Link} to="/chat_connector/create">{t('bots.add')}</Button>
      </Group>
      {isError && <Alert color="red">{t('bots.requestFailed')}</Alert>}
      {isFetching && !data && <Loader size="sm" />}
      {bots.length > 0 && (
        <Group gap="xs">
          {bots.map(bot => (
            <Button
              key={bot.id}
              variant={selected?.id === bot.id ? 'filled' : 'default'}
              onClick={() => setParams({ id: String(bot.id) })}
              leftSection={connectorIcon(bot.type, 16)}>
              {bot.name}
            </Button>
          ))}
        </Group>
      )}
      {selected && <BotDetails key={selected.id} bot={selected} />}
      {data && bots.length === 0 && <Text c="dimmed">{t('bots.empty')}</Text>}
    </Stack>
  );
}

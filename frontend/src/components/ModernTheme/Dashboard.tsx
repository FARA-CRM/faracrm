import { useState } from 'react';
import { Card, Group, ScrollArea, SimpleGrid, Stack, Text, Title } from '@mantine/core';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useGetChatsQuery } from '@/services/api/chat';
import { useSearchCountQuery, useSearchQuery } from '@/services/api/crudApi';
import type { FilterExpression } from '@/services/api/crudTypes';

function Metric({ path, title, value }: { path: string; title: string; value: number | string }) {
  return (
    <Card component={Link} to={path} withBorder radius="md" p="lg">
      <Text size="sm" c="dimmed">{title}</Text>
      <Text size="xl" fw={700} mt="xs">{value}</Text>
    </Card>
  );
}

function Count({ model, title, filter = [] }: {
  model: string;
  title: string;
  filter?: FilterExpression;
}) {
  const { data } = useSearchCountQuery({ model, filter });
  return <Metric path={`/${model}`} title={title} value={data ?? '—'} />;
}

function OverdueTasks({ title }: { title: string }) {
  const { data: stages } = useSearchQuery({
    model: 'task_stage',
    fields: ['id'],
    filter: [['is_closed', '=', false]],
    limit: 1000,
  });
  const stageIds = stages?.data.map(stage => stage.id) ?? [];
  const allStagesLoaded = stages != null && stageIds.length === stages.total;
  const [cutoff] = useState(() => new Date().toISOString());
  const { data } = useSearchCountQuery(
    { model: 'tasks', filter: [['date_deadline', '<', cutoff], ['stage_id', 'in', stageIds]] },
    { skip: !allStagesLoaded || stageIds.length === 0 },
  );

  return (
    <Metric path="/tasks" title={title}
      value={allStagesLoaded && stageIds.length === 0 ? 0 : data ?? '—'} />
  );
}

function ChatCount({ title }: { title: string }) {
  const { data } = useGetChatsQuery({ limit: 100 });
  const unread = data?.data?.filter(chat => (chat.unread_count ?? 0) > 0).length;
  return <Metric path="/chat" title={title} value={unread ?? '—'} />;
}

function OrdersByStage({ title }: { title: string }) {
  const { data } = useSearchQuery({ model: 'sale_stage', fields: ['id', 'name'], limit: 100 });
  if (!data?.data?.length) return null;
  return (
    <Stack gap="sm">
      <Title order={2} size="h4">{title}</Title>
      <SimpleGrid cols={{ base: 1, xs: 2, lg: 3 }}>
        {data.data.map(stage => (
          <Count key={stage.id} model="sales" title={String(stage.name)}
            filter={[[ 'stage_id', '=', stage.id ]]} />
        ))}
      </SimpleGrid>
    </Stack>
  );
}

export default function Dashboard({ paths }: { paths: string[] }) {
  const { i18n } = useTranslation();
  const ru = i18n.language.startsWith('ru');
  const available = (model: string) => paths.some(path => path.split('?')[0] === `/${model}`);
  return (
    <ScrollArea h="100%" offsetScrollbars>
      <Stack maw={1180} mx="auto" p={{ base: 'sm', md: 'xl' }} gap="xl">
        <Group justify="space-between">
          <Title order={1}>{ru ? 'Главная' : 'Home'}</Title>
          {available('apps') && (
            <Text component={Link} to="/apps" c="blue">
              {ru ? 'Управление приложениями' : 'Manage apps'}
            </Text>
          )}
        </Group>
        <SimpleGrid cols={{ base: 1, xs: 2, xl: 4 }}>
          {available('chat') && <ChatCount title={ru ? 'Непрочитанные чаты (до 100 диалогов)' : 'Unread chats (up to 100)'} />}
          {available('leads') && <Count model="leads" title={ru ? 'Лиды без ответственного' : 'Unassigned leads'} filter={[[ 'user_id', '=', null ]]} />}
          {available('sales') && <Count model="sales" title={ru ? 'Заказы' : 'Orders'} />}
          {available('tasks') && <OverdueTasks title={ru ? 'Просроченные задачи' : 'Overdue tasks'} />}
          {available('marketing_publication') && (
            <Count model="marketing_publication" title={ru ? 'Запланированные публикации' : 'Scheduled posts'}
              filter={[[ 'state', '=', 'planned' ]]} />
          )}
        </SimpleGrid>
        {available('sales') && available('sale_stage') && <OrdersByStage title={ru ? 'Заказы по стадиям' : 'Orders by stage'} />}
      </Stack>
    </ScrollArea>
  );
}

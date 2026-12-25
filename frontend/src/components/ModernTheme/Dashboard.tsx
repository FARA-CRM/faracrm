import { type ReactNode, useMemo, useState } from 'react';
import {
  Badge,
  Box,
  Button,
  Card,
  Center,
  Group,
  Paper,
  Progress,
  ScrollArea,
  SimpleGrid,
  Skeleton,
  Stack,
  Text,
  ThemeIcon,
  Title,
} from '@mantine/core';
import {
  IconAlertCircle,
  IconApps,
  IconArrowUpRight,
  IconCalendarEvent,
  IconChecklist,
  IconLayoutDashboard,
  IconMessageCircle,
  IconShoppingCart,
  IconUserPlus,
} from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { useSelector } from 'react-redux';
import { useTranslation } from 'react-i18next';
import { useGetChatsQuery } from '@/services/api/chat';
import { useSearchCountQuery, useSearchQuery } from '@/services/api/crudApi';
import type { FilterExpression } from '@/services/api/crudTypes';
import { useVisibleMenu } from '@/hooks/useVisibleMenu';
import { selectCurrentSession } from '@/slices/authSlice';
import classes from './Dashboard.module.css';

interface MetricProps {
  path: string;
  title: string;
  subtitle?: string;
  value?: number | string;
  loading?: boolean;
  icon: ReactNode;
  color: string;
  highlight?: 'danger' | 'primary';
}

function Metric({
  path,
  title,
  subtitle,
  value,
  loading = false,
  icon,
  color,
  highlight,
}: MetricProps) {
  const valueColor =
    highlight === 'danger'
      ? 'red'
      : highlight === 'primary'
        ? 'blue'
        : undefined;

  return (
    <Card
      component={Link}
      to={path}
      withBorder
      radius="md"
      p="lg"
      className={classes.metricCard}>
      <Group justify="space-between" align="flex-start" wrap="nowrap" mb="md">
        <ThemeIcon variant="light" color={color} size={40} radius="md">
          {icon}
        </ThemeIcon>
        <IconArrowUpRight
          size={18}
          className={classes.metricArrow}
          color="var(--mantine-color-dimmed)"
        />
      </Group>

      <Text size="sm" c="dimmed" fw={500} lineClamp={1}>
        {title}
      </Text>

      {loading ? (
        <Skeleton height={32} width={72} mt={6} radius="sm" />
      ) : (
        <Text size="28px" fw={700} lh={1.2} mt={4} c={valueColor}>
          {value ?? '—'}
        </Text>
      )}

      {subtitle && (
        <Text size="xs" c="dimmed" mt={6} lineClamp={1}>
          {subtitle}
        </Text>
      )}
    </Card>
  );
}

function Count({
  model,
  title,
  subtitle,
  icon,
  color,
  filter = [],
}: {
  model: string;
  title: string;
  subtitle?: string;
  icon: ReactNode;
  color: string;
  filter?: FilterExpression;
}) {
  const { data, isLoading } = useSearchCountQuery({ model, filter });
  return (
    <Metric
      path={`/${model}`}
      title={title}
      subtitle={subtitle}
      value={data}
      loading={isLoading}
      icon={icon}
      color={color}
    />
  );
}

function OverdueTasks({
  title,
  subtitle,
}: {
  title: string;
  subtitle: string;
}) {
  const { data: stages, isLoading: stagesLoading } = useSearchQuery({
    model: 'task_stage',
    fields: ['id'],
    filter: [['is_closed', '=', false]],
    limit: 1000,
  });
  const stageIds = stages?.data.map(stage => stage.id) ?? [];
  const allStagesLoaded = stages != null && stageIds.length === stages.total;
  const [cutoff] = useState(() => new Date().toISOString());
  const skipTasks = !allStagesLoaded || stageIds.length === 0;

  const { data, isLoading: tasksLoading } = useSearchCountQuery(
    {
      model: 'tasks',
      filter: [
        ['date_deadline', '<', cutoff],
        ['stage_id', 'in', stageIds],
      ],
    },
    { skip: skipTasks },
  );

  const count = allStagesLoaded && stageIds.length === 0 ? 0 : data;
  const isOverdue = typeof count === 'number' && count > 0;

  return (
    <Metric
      path="/tasks"
      title={title}
      subtitle={subtitle}
      value={count}
      loading={stagesLoading || (!skipTasks && tasksLoading)}
      icon={<IconAlertCircle size={22} stroke={1.75} />}
      color={isOverdue ? 'red' : 'teal'}
      highlight={isOverdue ? 'danger' : undefined}
    />
  );
}

function ChatCount({ title, subtitle }: { title: string; subtitle: string }) {
  const { data, isLoading } = useGetChatsQuery({ limit: 100 });
  const unread = data?.data?.filter(
    chat => (chat.unread_count ?? 0) > 0,
  ).length;
  const hasUnread = typeof unread === 'number' && unread > 0;

  return (
    <Metric
      path="/chat"
      title={title}
      subtitle={subtitle}
      value={unread}
      loading={isLoading}
      icon={<IconMessageCircle size={22} stroke={1.75} />}
      color="blue"
      highlight={hasUnread ? 'primary' : undefined}
    />
  );
}

function StageCard({
  stageId,
  stageName,
  totalOrders,
  ordersLabel,
}: {
  stageId: number;
  stageName: string;
  totalOrders: number;
  ordersLabel: string;
}) {
  const { data, isLoading } = useSearchCountQuery({
    model: 'sales',
    filter: [['stage_id', '=', stageId]],
  });

  const count = typeof data === 'number' ? data : 0;
  const percent =
    totalOrders > 0
      ? Math.min(100, Math.round((count / totalOrders) * 100))
      : 0;

  return (
    <Card
      component={Link}
      to={`/sales?stage_id=${stageId}`}
      withBorder
      radius="md"
      p="md"
      className={classes.stageCard}>
      <Group justify="space-between" align="center" mb={8} wrap="nowrap">
        <Group gap={8} wrap="nowrap" style={{ minWidth: 0 }}>
          <Box
            w={8}
            h={8}
            style={{
              borderRadius: '50%',
              backgroundColor: 'var(--mantine-color-violet-6)',
              flexShrink: 0,
            }}
          />
          <Text size="sm" fw={600} lineClamp={1}>
            {stageName}
          </Text>
        </Group>
        {totalOrders > 0 && !isLoading && (
          <Badge variant="light" color="gray" size="xs" radius="sm">
            {percent}%
          </Badge>
        )}
      </Group>

      {isLoading ? (
        <Skeleton height={26} width={56} radius="sm" />
      ) : (
        <Group align="baseline" gap={6}>
          <Text size="xl" fw={700}>
            {data ?? '—'}
          </Text>
          <Text size="xs" c="dimmed">
            {ordersLabel}
          </Text>
        </Group>
      )}

      <Progress
        value={isLoading ? 0 : percent}
        size="xs"
        radius="xl"
        color="violet"
        mt="sm"
      />
    </Card>
  );
}

function OrdersByStage({
  title,
  subtitle,
  ordersLabel,
}: {
  title: string;
  subtitle: string;
  ordersLabel: string;
}) {
  const { data: stagesData, isLoading } = useSearchQuery({
    model: 'sale_stage',
    fields: ['id', 'name'],
    limit: 100,
  });
  const { data: totalOrders } = useSearchCountQuery({
    model: 'sales',
    filter: [],
  });

  if (isLoading) {
    return (
      <Paper withBorder radius="md" p="lg" className={classes.sectionPaper}>
        <Skeleton height={22} width={200} mb="md" />
        <SimpleGrid cols={{ base: 1, xs: 2, lg: 3 }} spacing="md">
          <Skeleton height={96} radius="md" />
          <Skeleton height={96} radius="md" />
          <Skeleton height={96} radius="md" />
        </SimpleGrid>
      </Paper>
    );
  }

  if (!stagesData?.data?.length) return null;

  return (
    <Paper withBorder radius="md" p="lg" className={classes.sectionPaper}>
      <Group justify="space-between" align="flex-end" mb="md">
        <div>
          <Title order={2} size="h4">
            {title}
          </Title>
          <Text size="xs" c="dimmed" mt={2}>
            {subtitle}
          </Text>
        </div>
        {typeof totalOrders === 'number' && (
          <Badge variant="light" color="violet" size="md" radius="sm">
            {totalOrders} {ordersLabel}
          </Badge>
        )}
      </Group>

      <SimpleGrid cols={{ base: 1, xs: 2, lg: 3 }} spacing="md">
        {stagesData.data.map(stage => (
          <StageCard
            key={stage.id}
            stageId={Number(stage.id)}
            stageName={String(stage.name)}
            totalOrders={typeof totalOrders === 'number' ? totalOrders : 0}
            ordersLabel={ordersLabel}
          />
        ))}
      </SimpleGrid>
    </Paper>
  );
}

export default function Dashboard() {
  const { i18n } = useTranslation();
  const ru = i18n.language.startsWith('ru');
  const session = useSelector(selectCurrentSession);
  const { availablePaths } = useVisibleMenu();

  const userName = session?.user_id?.name;

  const canAccess = useMemo(() => {
    const isAdmin = !!session?.user_id?.is_admin;
    const roleIds = session?.user_id?.role_ids || [];
    const hasExplicitAccessRules = roleIds.some(
      (role: any) =>
        Array.isArray(role?.access_ids) && role.access_ids.length > 0,
    );

    return (model: string) => {
      const inMenu = availablePaths.some(
        path => path.split('?')[0] === `/${model}`,
      );
      if (!inMenu) return false;
      if (isAdmin || !hasExplicitAccessRules) return true;

      return roleIds.some((role: any) =>
        (role?.access_ids || []).some(
          (acc: any) =>
            (acc?.model_name === model || acc?.model_id?.model === model) &&
            acc?.perm_read !== false,
        ),
      );
    };
  }, [availablePaths, session?.user_id]);

  const showChat = canAccess('chat');
  const showLeads = canAccess('leads');
  const showSales = canAccess('sales');
  const showTasks = canAccess('tasks');
  const showMarketing = canAccess('marketing_publication');
  const showSaleStages = showSales && canAccess('sale_stage');
  const hasAnyWidget =
    showChat || showLeads || showSales || showTasks || showMarketing;

  return (
    <ScrollArea h="100%" offsetScrollbars>
      <Stack maw={1200} mx="auto" p={{ base: 'sm', md: 'xl' }} gap="xl">
        <Group justify="space-between" align="flex-end" wrap="wrap" gap="sm">
          <div>
            <Title order={1} size="h2">
              {userName
                ? ru
                  ? `Добро пожаловать, ${userName}`
                  : `Welcome back, ${userName}`
                : ru
                  ? 'Рабочий стол'
                  : 'Dashboard'}
            </Title>
            <Text size="sm" c="dimmed" mt={4}>
              {ru
                ? 'Сводка ключевых показателей по доступным разделам'
                : 'Key metrics overview across your available modules'}
            </Text>
          </div>

          {canAccess('apps') && (
            <Button
              component={Link}
              to="/apps"
              variant="light"
              size="sm"
              leftSection={<IconApps size={16} />}>
              {ru ? 'Управление приложениями' : 'Manage apps'}
            </Button>
          )}
        </Group>

        {hasAnyWidget ? (
          <SimpleGrid cols={{ base: 1, xs: 2, lg: 3, xl: 4 }} spacing="md">
            {showChat && (
              <ChatCount
                title={ru ? 'Непрочитанные чаты' : 'Unread chats'}
                subtitle={
                  ru ? 'Среди последних 100 диалогов' : 'In last 100 threads'
                }
              />
            )}
            {showLeads && (
              <Count
                model="leads"
                title={ru ? 'Лиды без ответственного' : 'Unassigned leads'}
                subtitle={ru ? 'Требуют распределения' : 'Awaiting assignment'}
                icon={<IconUserPlus size={22} stroke={1.75} />}
                color="orange"
                filter={[['user_id', '=', null]]}
              />
            )}
            {showSales && (
              <Count
                model="sales"
                title={ru ? 'Всего заказов' : 'Total orders'}
                subtitle={
                  ru
                    ? 'Все активные и закрытые сделки'
                    : 'All deals in pipeline'
                }
                icon={<IconShoppingCart size={22} stroke={1.75} />}
                color="violet"
              />
            )}
            {showTasks && (
              <OverdueTasks
                title={ru ? 'Просроченные задачи' : 'Overdue tasks'}
                subtitle={
                  ru
                    ? 'Открытые задачи с истёкшим сроком'
                    : 'Open past-due tasks'
                }
              />
            )}
            {showMarketing && (
              <Count
                model="marketing_publication"
                title={ru ? 'Запланированные посты' : 'Scheduled posts'}
                subtitle={ru ? 'Ожидают публикации' : 'Queued for publishing'}
                icon={<IconCalendarEvent size={22} stroke={1.75} />}
                color="cyan"
                filter={[['state', '=', 'planned']]}
              />
            )}
          </SimpleGrid>
        ) : (
          <Paper withBorder radius="md" p="xl" className={classes.sectionPaper}>
            <Center py="lg">
              <Stack align="center" gap="sm" maw={420} ta="center">
                <ThemeIcon size={48} radius="xl" variant="light" color="blue">
                  <IconLayoutDashboard size={26} />
                </ThemeIcon>
                <Title order={3} size="h4">
                  {ru ? 'Нет доступных виджетов' : 'No widgets available'}
                </Title>
                <Text size="sm" c="dimmed">
                  {ru
                    ? 'Для вашей роли пока не подключены разделы со статистикой или не установлены приложения.'
                    : 'No analytics modules are enabled for your role or installed in this workspace yet.'}
                </Text>
                {canAccess('apps') && (
                  <Button
                    component={Link}
                    to="/apps"
                    variant="light"
                    mt="xs"
                    leftSection={<IconChecklist size={16} />}>
                    {ru ? 'Открыть каталог приложений' : 'Browse apps'}
                  </Button>
                )}
              </Stack>
            </Center>
          </Paper>
        )}

        {showSaleStages && (
          <OrdersByStage
            title={ru ? 'Заказы по стадиям' : 'Orders by stage'}
            subtitle={
              ru
                ? 'Распределение сделок по этапам воронки продаж'
                : 'Distribution of orders across sales pipeline stages'
            }
            ordersLabel={ru ? 'шт.' : 'orders'}
          />
        )}
      </Stack>
    </ScrollArea>
  );
}

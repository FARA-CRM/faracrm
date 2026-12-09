import { useState, useRef, useCallback, useEffect } from 'react';
import {
  ActionIcon,
  Indicator,
  Group,
  Text,
  Box,
  CloseButton,
} from '@mantine/core';
import {
  IconBell,
  IconNotes,
  IconPaperclip,
  IconMessageCircle,
  IconPhone,
} from '@tabler/icons-react';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import { useSearchQuery } from '@/services/api/crudApi';
import {
  useGetRecordMessagesCountQuery,
  useResolveRecordPartnerChatQuery,
} from '@/services/api/chat';
import { useHasWorkspaceApp } from '@/hooks/useWorkspaceApps';
import { useInstalledApps } from '@/hooks/useInstalledApps';
import { ActivityPanel } from './ActivityPanel';
import { MessagesPanel } from './MessagesPanel';
import { AttachmentsPanel } from './AttachmentsPanel';
import { PartnerChatPanel } from './PartnerChatPanel';
import { CallsPanel } from './CallsPanel';

// «Чат» (переписка с клиентом) и «Звонки» доступны только там, где есть
// партнёр: форма партнёра (сама запись), лида и заказа (их partner_id).
// Партнёра записи резолвит GET /records/{model}/{id}/partner_chat.
const FEED_MODELS = new Set(['leads', 'partners', 'sales']);

const COUNT_LIMIT = 80;
const PANEL_MIN_WIDTH = 300;
const PANEL_MAX_WIDTH = 700;
const PANEL_DEFAULT_WIDTH = 400;
const PANEL_STORAGE_KEY = 'formPanelWidth';

interface FormPanelsProps {
  resModel: string;
  resId: number;
}

export type PanelType =
  | 'activities'
  | 'messages'
  | 'attachments'
  | 'feed'
  | 'calls'
  | null;

/**
 * Badge icons for toolbar.
 * Renders 3 icons with counters.
 * Does NOT render the panel itself — see FormPanelSide.
 */
export function FormPanelsBadges({
  resModel,
  resId,
  activePanel,
  openedPanels,
  onToggle,
}: FormPanelsProps & {
  activePanel: PanelType;
  openedPanels?: PanelType[];
  onToggle: (panel: PanelType) => void;
}) {
  const { t } = useTranslation(['activity', 'common']);

  // Активности и заметки — части приложений «Активности» и «Общение». Без
  // них в «Рабочем месте» бейджи не рисуем и не считаем: их запросы упёрлись
  // бы в отказ доступа (портальный пользователь маркетплейса) — та же логика,
  // что у виджетов шапки. Вложения есть у всех.
  const hasApp = useHasWorkspaceApp();
  const { isInstalled } = useInstalledApps();
  const activitiesEnabled = hasApp('activity') && isInstalled('activity');
  const messagesEnabled = hasApp('communication');
  const feedEnabled = FEED_MODELS.has(resModel);
  // «Звонки» — там же, где «Чат», и только с установленной телефонией
  // (без неё маршрутов модели call нет).
  const callsEnabled = feedEnabled && isInstalled('chat_phone');

  // ─── Counts ─────────────────────────────────────────────────
  // API limit:0 не возвращает пустой data, поэтому запрашиваем
  // COUNT_LIMIT+1 записей и считаем data.length

  const { data: activitiesData } = useSearchQuery(
    {
      model: 'activity',
      fields: ['id'],
      filter: [
        ['res_model', '=', resModel],
        ['res_id', '=', resId],
        ['active', '=', true],
        ['done', '=', false],
      ],
      limit: COUNT_LIMIT + 1,
    },
    { skip: !activitiesEnabled },
  );

  // chat_message: auto-CRUD отключён (права через ChatMember),
  // поэтому для бейджика используем выделенный эндпоинт,
  // возвращающий только число.
  const { data: messagesData } = useGetRecordMessagesCountQuery(
    { resModel, resId },
    { skip: !messagesEnabled },
  );

  const { data: attachmentsData } = useSearchQuery({
    model: 'attachments',
    fields: ['id'],
    filter: [
      ['res_model', '=', resModel],
      ['res_id', '=', resId],
      ['folder', '=', false],
    ],
    limit: COUNT_LIMIT + 1,
  });

  // Звонки считаем по партнёру записи (тот же резолв, что у панели «Чат»,
  // RTK отдаёт из кеша), а не по res_model/res_id: у звонка ссылки на
  // запись нет, ключ — партнёр.
  const { data: partnerData } = useResolveRecordPartnerChatQuery(
    { resModel, resId },
    { skip: !feedEnabled },
  );
  const partnerId = partnerData?.partner_id ?? null;
  const { data: callsData } = useSearchQuery(
    {
      model: 'call',
      fields: ['id'],
      filter: [
        ['partner_id', '=', partnerId ?? 0],
        ['active', '=', true],
      ],
      limit: COUNT_LIMIT + 1,
    },
    { skip: !callsEnabled || !partnerId },
  );

  const activityCount = activitiesData?.data?.length || 0;
  const messageCount = messagesData?.total || 0;
  const unreadMessageCount = messagesData?.unread || 0;
  const attachmentCount = attachmentsData?.data?.length || 0;
  const callCount = callsData?.data?.length || 0;

  const formatCount = (count: number) =>
    count > COUNT_LIMIT ? `${COUNT_LIMIT}+` : String(count);

  // Иконка серая, если по этой вкладке ничего нет. Иначе — акцент
  // цветом через ActionIcon color (bleed при subtle variant сильный).
  const isOpen = (panel: PanelType) => openedPanels?.includes(panel) ?? activePanel === panel;
  const iconColor = (count: number, active: PanelType) =>
    isOpen(active) ? undefined : count > 0 ? 'blue' : 'gray';

  // messages-панель = record-чат внутренних заметок команды → «Заметки».
  // Клиентская переписка вынесена в отдельную панель «Лента» (feed).


  return (
    <Group gap={4}>
      {activitiesEnabled && (
        <Indicator
          label={formatCount(activityCount)}
          size={14}
          disabled={activityCount === 0}
          color="orange"
          offset={4}>
          <ActionIcon
            variant={isOpen('activities') ? 'filled' : 'subtle'}
            color={iconColor(activityCount, 'activities')}
            size="md"
            onClick={() => onToggle('activities')}
            aria-label={recordPanelTitle(t, 'activities')} aria-pressed={isOpen('activities')}
            title={recordPanelTitle(t, 'activities')}>
            <IconBell size={18} />
          </ActionIcon>
        </Indicator>
      )}

      {messagesEnabled && (
        <Indicator
          label={formatCount(unreadMessageCount)}
          size={14}
          disabled={unreadMessageCount === 0}
          color="blue"
          offset={4}>
          <ActionIcon
            variant={isOpen('messages') ? 'filled' : 'subtle'}
            color={iconColor(messageCount, 'messages')}
            size="md"
            onClick={() => onToggle('messages')}
            aria-label={recordPanelTitle(t, 'messages')} aria-pressed={isOpen('messages')}
            title={recordPanelTitle(t, 'messages')}>
            <IconNotes size={18} />
          </ActionIcon>
        </Indicator>
      )}

      {/* Лента — клиентская переписка (только лид/партнёр). Счётчик не
          показываем (v1): unread ленты считается отдельно, бейдж без числа. */}
      {feedEnabled && (
        <ActionIcon
          variant={isOpen('feed') ? 'filled' : 'subtle'}
          color={isOpen('feed') ? undefined : 'gray'}
          size="md"
          onClick={() => onToggle('feed')}
          aria-label={recordPanelTitle(t, 'feed')} aria-pressed={isOpen('feed')}
            title={recordPanelTitle(t, 'feed')}>
          <IconMessageCircle size={18} />
        </ActionIcon>
      )}

      {/* Звонки — отфильтрованный вид коммуникаций с клиентом (в «Чате» они
          подмешаны в переписку), не зависит от наличия чата. */}
      {callsEnabled && (
        <Indicator
          label={formatCount(callCount)}
          size={14}
          disabled={callCount === 0}
          color="grape"
          offset={4}>
          <ActionIcon
            variant={isOpen('calls') ? 'filled' : 'subtle'}
            color={iconColor(callCount, 'calls')}
            size="md"
            onClick={() => onToggle('calls')}
            aria-label={recordPanelTitle(t, 'calls')} aria-pressed={isOpen('calls')}
            title={recordPanelTitle(t, 'calls')}>
            <IconPhone size={18} />
          </ActionIcon>
        </Indicator>
      )}

      <Indicator
        label={formatCount(attachmentCount)}
        size={14}
        disabled={attachmentCount === 0}
        color="green"
        offset={4}>
        <ActionIcon
          variant={isOpen('attachments') ? 'filled' : 'subtle'}
          color={iconColor(attachmentCount, 'attachments')}
          size="md"
          onClick={() => onToggle('attachments')}
          aria-label={recordPanelTitle(t, 'attachments')} aria-pressed={isOpen('attachments')}
            title={recordPanelTitle(t, 'attachments')}>
          <IconPaperclip size={18} />
        </ActionIcon>
      </Indicator>
    </Group>
  );
}

/**
 * Resizable side panel that renders inline as part of the layout.
 * Place next to form content in a flex container.
 */
export function FormPanelSide({
  resModel,
  resId,
  activePanel,
  onClose,
}: FormPanelsProps & {
  activePanel: PanelType;
  onClose: () => void;
}) {
  const { t } = useTranslation(['activity', 'common']);

  // Restore width from localStorage
  const [panelWidth, setPanelWidth] = useState(() => {
    const saved = localStorage.getItem(PANEL_STORAGE_KEY);
    const parsed = saved ? parseInt(saved, 10) : NaN;
    return isNaN(parsed)
      ? PANEL_DEFAULT_WIDTH
      : Math.min(Math.max(parsed, PANEL_MIN_WIDTH), PANEL_MAX_WIDTH);
  });

  const isResizing = useRef(false);
  const startX = useRef(0);
  const startWidth = useRef(0);

  const handleMouseDown = useCallback(
    (e: React.MouseEvent) => {
      e.preventDefault();
      isResizing.current = true;
      startX.current = e.clientX;
      startWidth.current = panelWidth;

      const handleMouseMove = (ev: MouseEvent) => {
        if (!isResizing.current) return;
        // Drag LEFT = increase width (panel is on the right)
        const delta = startX.current - ev.clientX;
        const newWidth = Math.min(
          Math.max(startWidth.current + delta, PANEL_MIN_WIDTH),
          PANEL_MAX_WIDTH,
        );
        setPanelWidth(newWidth);
      };

      const handleMouseUp = () => {
        isResizing.current = false;
        document.removeEventListener('mousemove', handleMouseMove);
        document.removeEventListener('mouseup', handleMouseUp);
        document.body.style.cursor = '';
        document.body.style.userSelect = '';
        // Persist
        localStorage.setItem(PANEL_STORAGE_KEY, String(panelWidth));
      };

      document.addEventListener('mousemove', handleMouseMove);
      document.addEventListener('mouseup', handleMouseUp);
      document.body.style.cursor = 'col-resize';
      document.body.style.userSelect = 'none';
    },
    [panelWidth],
  );

  // Save on width changes
  useEffect(() => {
    localStorage.setItem(PANEL_STORAGE_KEY, String(panelWidth));
  }, [panelWidth]);

  if (!activePanel) return null;



  // Панели с собственным скроллом (чат-подобные) рендерятся без падинга и
  // без внешнего overflow — они управляют прокруткой сами.
  const selfScroll = activePanel === 'messages' || activePanel === 'feed';

  // На mobile панель рендерится внутри Drawer — не нужны фиксированные размеры и resize
  const isMobile = typeof window !== 'undefined' && window.innerWidth < 576;

  return (
    <Box
      style={{
        width: isMobile ? '100%' : panelWidth,
        minWidth: isMobile ? 0 : PANEL_MIN_WIDTH,
        maxWidth: isMobile ? '100%' : PANEL_MAX_WIDTH,
        minHeight: 0,
        height: isMobile ? '100%' : undefined,
        display: 'flex',
        flexShrink: 0,
        position: 'relative',
        overflow: 'hidden',
      }}>
      {/* Resize handle — только на desktop */}
      {!isMobile && (
        <Box
          onMouseDown={handleMouseDown}
          style={{
            position: 'absolute',
            left: 0,
            top: 0,
            bottom: 0,
            width: 4,
            cursor: 'col-resize',
            zIndex: 10,
            background: 'transparent',
          }}
          onMouseEnter={e => {
            (e.currentTarget as HTMLElement).style.background =
              'var(--mantine-color-blue-3)';
          }}
          onMouseLeave={e => {
            if (!isResizing.current) {
              (e.currentTarget as HTMLElement).style.background = 'transparent';
            }
          }}
        />
      )}

      {/* Panel content */}
      <Box
        style={{
          flex: 1,
          minHeight: 0,
          display: 'flex',
          flexDirection: 'column',
          borderLeft: isMobile
            ? 'none'
            : '1px solid var(--mantine-color-default-border)',
          overflow: 'hidden',
        }}>
        {/* Header */}
        <Group
          justify="space-between"
          px="sm"
          py="xs"
          style={{
            borderBottom: '1px solid var(--mantine-color-default-border)',
            flexShrink: 0,
          }}>
          <Text size="sm" fw={600}>
            {recordPanelTitle(t, activePanel)}
          </Text>
          <CloseButton size="sm" onClick={onClose} />
        </Group>

        {/* Panel body */}
        <Box
          p={selfScroll ? 0 : 'sm'}
          style={{
            flex: 1,
            overflowY: selfScroll ? 'hidden' : 'auto',
            overflowX: 'hidden',
            display: 'flex',
            flexDirection: 'column',
            minHeight: 0,
          }}>
          <RecordPanelContent resModel={resModel} resId={resId} panel={activePanel} />
        </Box>
      </Box>
    </Box>
  );
}

export function recordPanelTitle(t: TFunction<['activity', 'common']>, panel: NonNullable<PanelType>) {
  return {
    activities: t('activity:menu.activity', 'Активности'),
    messages: t('common:notes', 'Заметки'),
    attachments: t('common:attachments', 'Вложения'),
    feed: t('common:client_chat', 'Чат'),
    calls: t('common:calls', 'Звонки'),
  }[panel];
}

export function RecordPanelContent({ resModel, resId, panel }: FormPanelsProps & { panel: NonNullable<PanelType> }) {
  const Component = {
    activities: ActivityPanel,
    messages: MessagesPanel,
    attachments: AttachmentsPanel,
    feed: PartnerChatPanel,
    calls: CallsPanel,
  }[panel];
  return <Component resModel={resModel} resId={resId} />;
}

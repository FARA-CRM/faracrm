import { memo, startTransition, useEffect, useId, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { closestCenter, DndContext, PointerSensor, useSensor, useSensors } from '@dnd-kit/core';
import { arrayMove, SortableContext, useSortable, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { useLocalStorage } from '@mantine/hooks';
import { ActionIcon, Badge, Box, Button, Center, Group, Loader, Paper, Popover, Stack, Switch, Text, Title } from '@mantine/core';
import { IconBell, IconChevronDown, IconGripVertical, IconLayoutSidebarRightCollapse, IconListDetails, IconMessageCircle, IconNotes, IconPaperclip, IconPhone, IconSettings } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { FormSectionPreferencesContext } from '@/components/Form/FormContext';
import { BackToListButton, RecordPager } from '@/components/RecordNav';
import { DateTimeCell } from '@/components/ListCells/DateTimeCell';
import { ActivityPanel, AttachmentsPanel, MessagesPanel, PartnerChatPanel } from '@/components/Form/Panels';
import { CallsPanel } from '@/components/Form/Panels/CallsPanel';
import type { RecordFormLayoutProps } from '@/components/Form/Form';
import { useInstalledApps } from '@/hooks/useInstalledApps';
import { useHasWorkspaceApp } from '@/hooks/useWorkspaceApps';
import styles from './SalesRecordLayout.module.css';

const relatedIds = ['teamNotes', 'activities', 'clientCalls', 'attachments'] as const;
type RelatedId = typeof relatedIds[number];
const SalesClientChat = memo(PartnerChatPanel);
const relatedPanels = {
  teamNotes: { Icon: IconNotes, Component: memo(MessagesPanel) },
  activities: { Icon: IconBell, Component: memo(ActivityPanel) },
  clientCalls: { Icon: IconPhone, Component: memo(CallsPanel) },
  attachments: { Icon: IconPaperclip, Component: memo(AttachmentsPanel) },
};

export function SalesRecordLayout({ recordId, record, loadFailed, toolbar, form }: RecordFormLayoutProps) {
  const { t, i18n } = useTranslation('sales');
  const hasApp = useHasWorkspaceApp();
  const { isInstalled } = useInstalledApps();
  const communication = hasApp('communication');
  const activities = hasApp('activity') && isInstalled('activity');
  const calls = communication && isInstalled('chat_phone');
  const columns = useRef<HTMLDivElement>(null);
  const formSection = useRef<HTMLElement>(null);
  const chatSection = useRef<HTMLElement>(null);
  const chatToggle = useRef<HTMLButtonElement>(null);
  const settingsToggle = useRef<HTMLButtonElement>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const chatId = useId();
  const relatedId = useId();
  const relatedSection = useRef<HTMLElement>(null);
  const [widths, setWidths] = useLocalStorage<{ left: number; right: number }>({
    key: 'fara-sales-column-widths',
    defaultValue: { left: 40, right: 27 },
    getInitialValueInEffect: false,
  });
  const { left, right } = widths;
  const [panelVisibility, setPanelVisibility] = useLocalStorage<Record<string, boolean>>({
    key: 'fara-sales-panel-visibility',
    defaultValue: {},
    getInitialValueInEffect: false,
  });
  const visibility = {
    isOpen: (panel: string, defaultOpened: boolean) => panelVisibility?.[panel] ?? defaultOpened,
    setOpen: (panel: string, open: boolean) => setPanelVisibility(current => ({ ...current, [panel]: open })),
  };
  const chatOpen = communication && visibility.isOpen('clientChat', true);
  const [savedRelatedOrder, setRelatedOrder] = useLocalStorage<RelatedId[]>({
    key: 'fara-sales-related-panel-order',
    defaultValue: [...relatedIds],
  });
  const relatedOrder = [...new Set([...(Array.isArray(savedRelatedOrder) ? savedRelatedOrder : []), ...relatedIds])]
    .filter(id => relatedIds.includes(id));
  const enabled = { teamNotes: communication, activities, clientCalls: calls, attachments: true };
  const availableRelated = relatedOrder.filter(id => enabled[id]);
  const visibleRelated = availableRelated.filter(id => visibility.isOpen(`visible:${id}`, true));
  const relatedOpen = visibleRelated.length > 0 && visibility.isOpen('related', true);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
  );
  const resProps = { resModel: 'sales', resId: Number(recordId) };
  const hasRecord = !!record;
  const [panelsReady, setPanelsReady] = useState(false);
  useEffect(() => {
    if (!hasRecord) return;
    // Отдаём первый кадр форме и навигации, прежде чем монтировать чат и вложения.
    let panelFrame = 0;
    const formFrame = requestAnimationFrame(() => {
      panelFrame = requestAnimationFrame(() => startTransition(() => setPanelsReady(true)));
    });
    return () => {
      cancelAnimationFrame(formFrame);
      cancelAnimationFrame(panelFrame);
    };
  }, [hasRecord]);

  const [chatVisited, setChatVisited] = useState(false);
  useEffect(() => {
    if (panelsReady && chatOpen && !chatVisited) setChatVisited(true);
  }, [panelsReady, chatOpen, chatVisited]);

  const title = record?.name || t('workspace.order', { id: recordId });
  const stage = record?.stage_id?.name;
  const client = record?.partner_id?.name;

  function toggleChat() {
    visibility.setOpen('clientChat', !chatOpen);
    if (!chatOpen) requestAnimationFrame(() => chatSection.current?.scrollIntoView({ block: 'nearest' }));
  }

  function toggleRelated() {
    if (!visibleRelated.length) {
      setSettingsOpen(true);
      return;
    }

    visibility.setOpen('related', !relatedOpen);
    if (!relatedOpen) requestAnimationFrame(() => relatedSection.current?.scrollIntoView({ block: 'nearest' }));
  }

  function setRelatedVisible(id: RelatedId, visible: boolean) {
    setPanelVisibility(current => ({
      ...current,
      [`visible:${id}`]: visible,
      ...(visible ? { related: true } : {}),
    }));
  }

  function moveRelated(from: number, to: number) {
    if (from < 0 || to < 0 || to >= visibleRelated.length || from === to) return;
    const reordered = arrayMove(visibleRelated, from, to);
    let index = 0;
    setRelatedOrder(relatedOrder.map(id => visibleRelated.includes(id) ? reordered[index++] : id));
  }

  function divider(side: 'left' | 'right') {
    const first = side === 'left';
    const value = first ? left : right;
    const min = first ? 30 : 22;
    const max = first ? Math.min(50, 75 - right) : Math.min(38, 75 - left);
    const resize = (width: number) => setWidths(current => ({
      ...current,
      [side]: Math.min(max, Math.max(min, width)),
    }));

    return (
      <div className={styles.divider} data-side={side} role="separator" aria-orientation="vertical"
        aria-label={t(first ? 'workspace.formWidth' : 'workspace.relatedWidth')}
        aria-valuemin={min} aria-valuemax={max} aria-valuenow={Math.round(value)} tabIndex={0}
        onKeyDown={event => {
          if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
          event.preventDefault();
          if (event.key === 'Home') resize(min);
          else if (event.key === 'End') resize(max);
          else resize(value + (event.key === (first ? 'ArrowRight' : 'ArrowLeft') ? 3 : -3));
        }}
        onPointerDown={event => event.currentTarget.setPointerCapture(event.pointerId)}
        onPointerMove={event => {
          if (!event.currentTarget.hasPointerCapture(event.pointerId)) return;
          const bounds = columns.current?.getBoundingClientRect();
          if (!bounds?.width) return;
          const offset = first ? event.clientX - bounds.left : bounds.right - event.clientX;
          resize(offset / bounds.width * 100);
        }}>
        <IconGripVertical size={14} aria-hidden="true" />
      </div>
    );
  }

  return (
    <Box className={styles.root}>
      <Paper component="header" withBorder radius="md" className={styles.header}>
        <Group gap="xs" wrap="nowrap" className={styles.identity}>
          <Group gap={2} wrap="nowrap" className={styles.recordNavigation}>
            <BackToListButton model="sales" />
            <RecordPager />
          </Group>
          <Box className={styles.orderIdentity}>
            <Group gap={6} wrap="nowrap">
              <Title order={1} size="h3" className={styles.title} title={title}>{title}</Title>
              {stage && <Badge variant="default" size="md">{stage}</Badge>}
            </Group>
            {(client || record?.date_order) && (
              <Group gap={6} wrap="nowrap" className={styles.orderMeta}>
                {client && <Text size="xs" truncate>{client}</Text>}
                {client && record?.date_order && <Text size="xs" aria-hidden="true">·</Text>}
                {record?.date_order && <DateTimeCell value={record.date_order} format="date" locale={i18n.language} />}
              </Group>
            )}
          </Box>
        </Group>
        <Group gap={4} wrap="nowrap" className={styles.headerActions}>
          <Box className={styles.toolbar}>{toolbar}</Box>
          {communication && (
            <Button ref={chatToggle} size="compact-sm" variant={chatOpen ? 'filled' : 'default'}
              leftSection={<IconMessageCircle size={16} aria-hidden="true" />}
              aria-expanded={chatOpen} aria-controls={record ? chatId : undefined}
              onClick={toggleChat}>
              {t('workspace.chat')}
            </Button>
          )}
          <Button size="compact-sm" variant={relatedOpen ? 'filled' : 'default'}
            leftSection={<IconListDetails size={16} aria-hidden="true" />}
            aria-expanded={relatedOpen} aria-controls={record ? relatedId : undefined}
            onClick={toggleRelated}>
            {t('workspace.related')}
          </Button>
          <Popover opened={settingsOpen} onChange={setSettingsOpen} position="bottom-end" width={245} withArrow shadow="md" trapFocus>
            <Popover.Target>
              <ActionIcon ref={settingsToggle} variant="default" size="md"
                aria-label={t('workspace.panelSettings')} title={t('workspace.panelSettings')}
                onClick={() => setSettingsOpen(current => !current)}>
                <IconSettings size={17} aria-hidden="true" />
              </ActionIcon>
            </Popover.Target>
            <Popover.Dropdown>
              <Stack gap="sm">
                <Text fw={600} size="sm">{t('workspace.panelSettings')}</Text>
                {communication && (
                  <Switch size="sm" label={t('workspace.chat')} checked={chatOpen}
                    onChange={event => visibility.setOpen('clientChat', event.currentTarget.checked)} />
                )}
                <Switch size="sm" label={t('workspace.related')} checked={relatedOpen}
                  disabled={!visibleRelated.length}
                  onChange={event => visibility.setOpen('related', event.currentTarget.checked)} />
                {availableRelated.map(id => (
                  <Switch key={id} size="sm" label={t('workspace.' + id)}
                    checked={visibleRelated.includes(id)}
                    onChange={event => setRelatedVisible(id, event.currentTarget.checked)} />
                ))}
              </Stack>
            </Popover.Dropdown>
          </Popover>
        </Group>
        {record && (
          <Group component="nav" gap={4} wrap="wrap" aria-label={t('workspace.sections')} className={styles.sectionNav}>
            <Button size="compact-sm" variant="default" onClick={() => formSection.current?.scrollIntoView()}>{t('workspace.orderDetails')}</Button>
          </Group>
        )}
      </Paper>
      {!record ? (
        <Center className={styles.loadState} p="md" role={loadFailed ? 'alert' : 'status'}>
          {loadFailed ? <Text size="sm">{t('workspace.loadError')}</Text> : <Loader size="sm" aria-label={t('workspace.loading')} />}
        </Center>
      ) : (
        <div className={styles.columns} data-chat={communication} data-chat-open={chatOpen} data-related-open={relatedOpen} ref={columns}
          style={{
            '--order-left': left + 'fr',
            '--order-chat': 100 - left - right + 'fr',
            '--order-chat-share': (100 - left - right) / 100,
            '--order-right': right + 'fr',
          } as CSSProperties}>
          <section ref={formSection} className={styles.form} aria-label={t('workspace.orderDetails')}>
            <FormSectionPreferencesContext.Provider value={visibility}>
              {form}
            </FormSectionPreferencesContext.Provider>
          </section>
          {communication && (<>
            {chatOpen && divider('left')}
            <Paper withBorder radius="md" component="section" ref={chatSection} id={chatId} hidden={!chatOpen} aria-label={t('workspace.clientChat')} className={styles.chat}>
              <Group gap="xs" px="sm" py="xs" wrap="nowrap" className={styles.chatHeader}>
                <IconMessageCircle size={18} aria-hidden="true" />
                <Title order={2} size="h4">{t('workspace.clientChat')}</Title>
                {client && <Text size="sm" truncate className={styles.chatCustomer}>{client}</Text>}
                <ActionIcon size="sm" variant="default" title={t('workspace.hideChat')} aria-label={t('workspace.hideChat')}
                  onClick={() => { toggleChat(); chatToggle.current?.focus(); }}>
                  <IconLayoutSidebarRightCollapse size={16} aria-hidden="true" />
                </ActionIcon>
              </Group>
              {panelsReady && (chatOpen || chatVisited)
                ? <SalesClientChat {...resProps} />
                : chatOpen && <Center p="sm"><Loader size="sm" /></Center>}
            </Paper>
            {relatedOpen && divider('right')}
          </>)}
          <aside ref={relatedSection} id={relatedId} hidden={!relatedOpen} className={styles.related} aria-label={t('workspace.related')}>
            <DndContext sensors={sensors} collisionDetection={closestCenter}
              accessibility={{ screenReaderInstructions: { draggable: t('workspace.reorderInstructions') } }}
              onDragEnd={({ active, over }) => {
                if (over) moveRelated(visibleRelated.indexOf(active.id as RelatedId), visibleRelated.indexOf(over.id as RelatedId));
              }}>
              <SortableContext items={visibleRelated} strategy={verticalListSortingStrategy}>
                {availableRelated.map(id => {
                  const index = visibleRelated.indexOf(id);
                  const { Icon, Component } = relatedPanels[id];
                  const title = t('workspace.' + id);
                  return (
                    <RelatedSection key={id} id={id} title={title} icon={<Icon size={18} />}
                      reorderLabel={t('workspace.reorderSection', { title })}
                      onMove={offset => moveRelated(index, index + offset)}
                      paneOpen={relatedOpen}
                      hidden={index < 0} hideLabel={t('workspace.hideRelated', { title })}
                      onHide={() => {
                        setRelatedVisible(id, false);
                        settingsToggle.current?.focus();
                      }}
                      open={visibility.isOpen(id, true)} onToggle={() => visibility.setOpen(id, !visibility.isOpen(id, true))}
                      bodyClass={id === 'teamNotes' ? styles.notes : undefined}>
                      {panelsReady && <Component {...resProps} />}
                    </RelatedSection>
                  );
                })}
              </SortableContext>
            </DndContext>
          </aside>
        </div>
      )}
    </Box>
  );
}

function RelatedSection({ id, title, icon, reorderLabel, onMove, paneOpen, hidden, hideLabel, onHide, open, onToggle, bodyClass, children }: {
  id: RelatedId;
  reorderLabel: string;
  onMove: (offset: number) => void;
  hidden: boolean;
  paneOpen: boolean;
  hideLabel: string;
  onHide: () => void;
  open: boolean;
  onToggle: () => void;
  title: string;
  icon: ReactNode;
  bodyClass?: string;
  children: ReactNode;
}) {
  const visible = paneOpen && open && !hidden;
  const [visited, setVisited] = useState(visible && !!children);
  const hasContent = !!children;
  useEffect(() => {
    if (visible && hasContent && !visited) setVisited(true);
  }, [visible, hasContent, visited]);

  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } =
    useSortable({ id, disabled: hidden });
  return (
    <Paper withBorder radius="md" component="details" open={open} hidden={hidden} className={styles.relatedCard}
      ref={setNodeRef} data-dragging={isDragging || undefined}
      style={{ transform: CSS.Transform.toString(transform), transition }}>
      <summary className={styles.summary} onClick={event => {
        event.preventDefault();
        onToggle();
      }}>
        <ActionIcon size="sm" variant="default" className={styles.sortGrip} ref={setActivatorNodeRef}
          {...attributes} {...listeners} aria-label={reorderLabel} title={reorderLabel}
          aria-keyshortcuts="ArrowUp ArrowDown"
          onKeyDown={event => {
            if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return;
            event.preventDefault();
            onMove(event.key === 'ArrowUp' ? -1 : 1);
          }}
          onClick={event => {
            event.preventDefault();
            event.stopPropagation();
          }}>
          <IconGripVertical size={14} aria-hidden="true" />
        </ActionIcon>
        {icon}
        <Text component="span" fw={600}>{title}</Text>
        <IconChevronDown size={16} aria-hidden="true" className={styles.chevron} />
        <ActionIcon size="sm" variant="default" title={hideLabel} aria-label={hideLabel} onClick={event => {
          event.preventDefault();
          event.stopPropagation();
          onHide();
        }}>
          <IconLayoutSidebarRightCollapse size={14} aria-hidden="true" />
        </ActionIcon>
      </summary>
      <div className={bodyClass ?? styles.relatedBody}>{(visible || visited) && children}</div>
    </Paper>
  );
}

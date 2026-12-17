import { useLocalStorage } from '@mantine/hooks';
import { useEffect, useRef, useState, type CSSProperties, type ReactNode, type RefObject } from 'react';
import { ActionIcon, Box, Button, Group, Menu, Paper, ScrollArea, Stack, Text, Title } from '@mantine/core';
import { IconChevronDown, IconColumns2, IconDotsVertical, IconGripHorizontal, IconGripVertical, IconLayoutGrid, IconListDetails, IconPlus, IconShoppingCart, IconUsers, IconX } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { confirmUnsavedForms } from '@/components/Form/unsavedForms';
import type { Chat } from '@/services/api/chat';
import { WorkspaceRecords, workspaceModels } from './WorkspaceRecords';
import { WorkspaceClientChats } from './WorkspaceClientChats';
import styles from './Workspace.module.css';

const viewIcons = { clients: IconUsers, leads: IconListDetails, orders: IconShoppingCart };
const views = Object.keys(viewIcons) as View[];
type View = keyof typeof viewIcons;
type LayoutSize = 1 | 2 | 3;
const slots = ['left', 'right', 'bottom'] as const;

export default function Workspace({ availableModels }: { availableModels: string[] }) {
  const { t } = useTranslation('workspace');
  const viewIds = views.filter(view => availableModels.includes(view === 'clients' ? 'chat' : workspaceModels[view]));
  if (!viewIds.length) {
    return <Stack justify="center" align="center" className={styles.workspace}>
      <Text size="sm">{t('workbench.noViews')}</Text>
    </Stack>;
  }

  return <WorkspacePanels key={viewIds.join(',')} viewIds={viewIds} />;
}

function WorkspacePanels({ viewIds }: { viewIds: View[] }) {
  const { t } = useTranslation('workspace');
  const [tabs, setTabs] = useState(viewIds);
  const [visible, setVisible] = useState(viewIds);
  const [active, setActive] = useState<View>(viewIds[0]);
  const [width, setWidth] = useLocalStorage({
    key: 'fara-workspace-column-width',
    defaultValue: 50,
    getInitialValueInEffect: false,
  });
  const [height, setHeight] = useLocalStorage({
    key: 'fara-workspace-row-height',
    defaultValue: 50,
    getInitialValueInEffect: false,
  });
  const [drag, setDrag] = useState<View>();
  const [chat, setChat] = useState<Chat | null>(null);
  const layout = useRef<HTMLDivElement>(null);
  const activeTab = useRef<HTMLButtonElement>(null);
  const columns = visible.length > 1;
  const stacked = visible.length === 3;
  const chatPartners = chat?.members
    .filter(member => member.member_type === 'partner' && Number.isSafeInteger(member.id))
    .map(member => member.id) ?? [];
  const partnerIds = viewIds.includes('clients')
    ? [...new Set(chatPartners)].sort((a, b) => a - b)
    : undefined;

  useEffect(() => {
    activeTab.current?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }, [active]);

  function activate(view: View) {
    setTabs(current => current.includes(view) ? current : [...current, view]);
    setVisible(current => {
      if (current.includes(view)) return current;
      if (!current.length) return [view];
      return current.map(item => item === active ? view : item);
    });
    setActive(view);
  }

  function canDiscardEmbedded(model?: string) {
    return confirmUnsavedForms(t('common:discardUnsavedForms'), { embedded: true, model });
  }

  function close(view: View) {
    if (!canDiscardEmbedded(view === 'clients' ? undefined : workspaceModels[view])) return;
    const rest = tabs.filter(tab => tab !== view);
    const remaining = visible.filter(tab => tab !== view);
    setTabs(rest);
    setVisible(remaining.length ? remaining : rest.slice(0, 1));
    if (active === view && rest.length) setActive(remaining[0] ?? rest[0]);
    if (view === 'clients') setChat(null);
  }

  function changeLayout(size: LayoutSize) {
    const ordered = [...new Set([...visible, ...tabs, ...viewIds])];
    const next = size === 1 ? [active] : ordered.slice(0, size);
    setTabs(current => [...new Set([...current, ...next])]);
    setVisible(next);
    if (!next.includes(active)) setActive(next[0]);
  }

  function move(view: View, index: number) {
    setVisible(current => {
      const currentIndex = current.indexOf(view);
      const next = [...current];
      if (currentIndex >= 0) next[currentIndex] = next[index];
      next[index] = view;
      return next;
    });
    setActive(view);
  }

  const showEmpty = tabs.length === 0;
  return <Stack gap={0} className={styles.workspace}>
    <Group gap="xs" wrap="nowrap" className={styles.toolbar}>
      <ScrollArea type="hover" scrollbars="x" scrollbarSize={4} className={styles.tabs}>
        <Group gap="xs" wrap="nowrap" className={styles.tabList} aria-label={t('workbench.openTabs')}>
          {tabs.map(view => <Group key={view} gap={0} wrap="nowrap" className={styles.tab} data-active={active === view} draggable
            onDragStart={event => {
              event.dataTransfer.setData('text/plain', view);
              event.dataTransfer.effectAllowed = 'move';
              setDrag(view);
            }}
            onDragEnd={() => setDrag(undefined)}>
            <Button size="compact-md" variant="transparent" className={styles.tabLabel}
              ref={active === view ? activeTab : undefined}
              aria-pressed={active === view} onClick={() => activate(view)}>
              {t('workbench.view.' + view)}
            </Button>
            <ActionIcon size="lg" variant="transparent" className={styles.tabClose}
              aria-label={t('workbench.closeNamed', { tab: t('workbench.view.' + view) })}
              onClick={() => close(view)}><IconX size={14} /></ActionIcon>
          </Group>)}
        </Group>
      </ScrollArea>
      <Menu position="bottom-end">
        <Menu.Target><ActionIcon size="lg" variant="default" aria-label={t('workbench.newTab')}><IconPlus size={18} /></ActionIcon></Menu.Target>
        <Menu.Dropdown>{viewIds.map(view => <Menu.Item key={view} onClick={() => activate(view)}>{t('workbench.view.' + view)}</Menu.Item>)}</Menu.Dropdown>
      </Menu>
      <Group gap={4} wrap="nowrap" className={styles.toolbarActions}>
        <ActionIcon size="lg" variant="default" className={styles.layoutToggle} aria-pressed={columns}
          aria-label={t(columns ? 'workbench.singlePane' : 'workbench.splitPane')}
          disabled={showEmpty || viewIds.length < 2}
          onClick={() => changeLayout(columns ? 1 : 2)}><IconColumns2 size={18} /></ActionIcon>
        {viewIds.length === 3 && (
          <ActionIcon size="lg" variant="default" className={styles.layoutToggle} aria-pressed={stacked}
            aria-label={t(stacked ? 'workbench.mergeRight' : 'workbench.splitRight')}
            disabled={showEmpty} onClick={() => changeLayout(stacked ? 2 : 3)}><IconLayoutGrid size={18} /></ActionIcon>
        )}
        <Menu position="bottom-end">
          <Menu.Target><ActionIcon size="lg" variant="default" aria-label={t('workbench.allTabs')}><IconChevronDown size={18} /></ActionIcon></Menu.Target>
          <Menu.Dropdown>{tabs.length ? tabs.map(view => <Menu.Item key={view} onClick={() => activate(view)}>{t('workbench.view.' + view)}</Menu.Item>)
            : <Menu.Label>{t('workbench.noTabs')}</Menu.Label>}</Menu.Dropdown>
        </Menu>
      </Group>
    </Group>
    <div ref={layout} className={styles.layout} data-columns={columns} data-stacked={stacked}
      style={{ '--left': `${width}fr`, '--right': `${100 - width}fr`, '--top': `${height}fr`, '--bottom': `${100 - height}fr` } as CSSProperties}>
      {tabs.map(view => {
        const index = visible.indexOf(view);
        const title = t('workbench.view.' + view);
        const ViewIcon = viewIcons[view];
        const renderHeader = (search?: ReactNode, pills?: ReactNode, recordPath?: string) => (
          <Group px="sm" py="xs" gap="xs" wrap="nowrap" className={styles.paneHeader} data-has-search={!!search}>
            <Group gap={6} wrap="nowrap" className={styles.paneTitle}>
              <ViewIcon size={20} aria-hidden="true" />
              <Title order={2} size="h4">{title}</Title>
            </Group>
            {pills}
            {search}
            <Menu position="bottom-end">
              <Menu.Target><ActionIcon variant="default" aria-label={t('workbench.paneActions')}><IconDotsVertical size={18} /></ActionIcon></Menu.Target>
              <Menu.Dropdown>
                {recordPath && <Menu.Item component={Link} to={recordPath}>{t('workbench.openRecord')}</Menu.Item>}
                {visible.length > 1 && <Menu.Item onClick={() => move(view, (index + 1) % visible.length)}>{t('workbench.move')}</Menu.Item>}
                <Menu.Item onClick={() => close(view)}>{t('workbench.closeTab')}</Menu.Item>
              </Menu.Dropdown>
            </Menu>
          </Group>
        );
        return (
          <Paper key={view} withBorder radius="md" className={styles.pane} data-focused={active === view}
            data-slot={slots[index] ?? 'hidden'} component="section" aria-label={title}
            onFocusCapture={() => setActive(view)} onPointerDown={() => setActive(view)}>
            {view === 'clients'
              ? <>{renderHeader()}<WorkspaceClientChats onChatChange={setChat} canSwitchChat={canDiscardEmbedded} /></>
              : <WorkspaceRecords key={chat?.id} view={view} partnerIds={partnerIds} hasChat={!!chat} renderHeader={renderHeader} />}
          </Paper>
        );
      })}
      {columns && <WorkspaceDivider layout={layout} value={width} onChange={setWidth} label={t('workbench.divider')} />}
      {stacked && <WorkspaceDivider layout={layout} value={height} onChange={setHeight} label={t('workbench.rowDivider')} horizontal />}
      {showEmpty && <Text size="sm" ta="center" mt="xl">{t('workbench.openPrompt')}</Text>}
      {drag && columns && visible.map((_, index) => <Box key={slots[index]} className={styles.drop} data-slot={slots[index]}
        onDragOver={event => event.preventDefault()} onDrop={event => {
          event.preventDefault();
          move(drag, index);
          setDrag(undefined);
        }}>{t('workbench.slot.' + slots[index])}</Box>)}
    </div>
  </Stack>;
}

function WorkspaceDivider({ layout, value, onChange, label, horizontal = false }: {
  layout: RefObject<HTMLDivElement | null>;
  value: number;
  onChange: (value: number) => void;
  label: string;
  horizontal?: boolean;
}) {
  const resize = (next: number) => onChange(Math.min(70, Math.max(30, next)));
  const decrease = horizontal ? 'ArrowUp' : 'ArrowLeft';
  const increase = horizontal ? 'ArrowDown' : 'ArrowRight';
  const Grip = horizontal ? IconGripHorizontal : IconGripVertical;
  return <div className={styles.divider} data-horizontal={horizontal || undefined}
    role="separator" aria-label={label} aria-orientation={horizontal ? 'horizontal' : 'vertical'}
    aria-valuemin={30} aria-valuemax={70} aria-valuenow={Math.round(value)} tabIndex={0}
    onKeyDown={event => {
      if (![decrease, increase, 'Home', 'End'].includes(event.key)) return;
      event.preventDefault();
      if (event.key === 'Home') resize(30);
      else if (event.key === 'End') resize(70);
      else resize(value + (event.key === decrease ? -5 : 5));
    }}
    onPointerDown={event => event.currentTarget.setPointerCapture(event.pointerId)}
    onPointerMove={event => {
      if (!event.currentTarget.hasPointerCapture(event.pointerId)) return;
      const bounds = layout.current?.getBoundingClientRect();
      if (!bounds) return;
      const ratio = horizontal
        ? (event.clientY - bounds.top) / bounds.height
        : (event.clientX - bounds.left) / bounds.width;
      if (Number.isFinite(ratio)) resize(ratio * 100);
    }}><Grip size={14} aria-hidden="true" /></div>;
}

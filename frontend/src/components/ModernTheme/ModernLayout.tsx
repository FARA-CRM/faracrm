import { workspacePath } from '@/fara_workspace/paths';
import { useEffect, useMemo, useState } from 'react';
import { AppShell, Badge, Box, Flex, Group, NavLink, ScrollArea, ActionIcon, Menu, Tooltip, Stack, Divider, Button } from '@mantine/core';
import { Link, matchPath, useLocation } from 'react-router-dom';
import { useLocalStorage, useMediaQuery } from '@mantine/hooks';
import { IconHome, IconLayoutSidebar, IconChevronLeft, IconCheck, IconPencil, IconColumns2, IconChevronRight, IconLayoutSidebarFilled } from '@tabler/icons-react';

import FaraRouters from '@/route/Routers';
import Logo from '@/components/Logo';
import { NavigationOrderModal } from '@/components/NavigationOrderModal';
import { useNavigationPreferences } from '@/hooks/useNavigationPreferences';
import UserMenu from '@/components/UserMenu';
import {
  AppVersionBanner,
  useIsOutdated,
} from '@/components/AppVersion/AppVersionBanner';
import { ChatNotification } from '@/components/ChatNotification';
import { useHeaderActions } from '@/shared/extensions/headerActions';
import {
  setLayoutAsideNode,
  useLayoutAsideWidth,
} from '@/shared/extensions/layoutAside';
import { useLayoutHeaderHidden } from '@/shared/extensions/layoutHeader';
import { ActivityNotification } from '@/fara_activity/ActivityNotification';
import { ChatWebSocketProvider } from '@/fara_chat/context';
import { CallProvider } from '@/fara_chat/context/CallContext';
import { CallWidget } from '@/fara_chat/components/CallWidget';
import { IncomingCallCard } from '@/fara_telephony/IncomingCallCard';
import { SipErrorBoundary, SipPhoneButton } from '@/fara_sip_phone';
import { NotificationListener } from '@/components/NotificationToast/NotificationToast';
import Dashboard from './Dashboard';
import { AppLauncher } from './AppLauncher';
import { HorizontalMenu } from './HorizontalMenu';
import { MobileSubmenuDrawer, WorkspaceSectionMenu } from './MobileSubmenuDrawer';
import { useWorkspaceLayout } from './ThemeContext';
import { WorkspaceSearch } from './WorkspaceSearch';
import { FaraPrint } from './FaraPrint';
import { ChatSections } from '@/fara_chat/components/ChatSections';
import classes from './ModernLayout.module.css';
import { useSelector } from 'react-redux';
import { useTranslation } from 'react-i18next';
import type { MenuGroup } from '@config/menuData';
import { getVisibleMenuItems } from '@config/menuData';
import { useInstalledApps } from '@/hooks/useInstalledApps';
import { useHasWorkspaceApp } from '@/hooks/useWorkspaceApps';

export function ModernLayout() {
  const location = useLocation();
  const workspace = useWorkspaceLayout();
  const isMobile = useMediaQuery('(max-width: 768px)');
  const usesAppDrawer = useMediaQuery('(width < 62em)');
  const { t, i18n } = useTranslation('workspace');
  const homeLabel = i18n.language.startsWith('ru') ? 'Главная' : 'Home';
  const ru = i18n.language.startsWith('ru');
  const [workspaceExpanded, setWorkspaceExpanded] = useLocalStorage({ key: 'fara-workspace-sidebar-expanded', defaultValue: false, getInitialValueInEffect: false });
  const [workspaceSidebarHidden, setWorkspaceSidebarHidden] = useLocalStorage({
    key: 'fara-workspace-sidebar-hidden', defaultValue: false, getInitialValueInEffect: false,
  });
  const [sidebar, setSidebar] = useState(() => localStorage.getItem('fara.sidebar.mode') ?? 'wide');
  const [width, setWidth] = useState(() => Number(localStorage.getItem('fara.sidebar.width')) || 200);
  const [resizing, setResizing] = useState(false);
  const [sidebarEditorOpen, setSidebarEditorOpen] = useState(false);
  const resize = (value: number) => setWidth(Math.min(320, Math.max(160, value)));
  useEffect(() => {
    localStorage.setItem('fara.sidebar.mode', sidebar);
    localStorage.setItem('fara.sidebar.width', String(width));
  }, [sidebar, width]);
  const workspaceSidebarWidth = workspaceExpanded ? 200 : 64;
  const sidebarWidth = workspace
    ? (workspaceSidebarHidden ? 0 : workspaceSidebarWidth)
    : sidebar === 'hidden' ? 0 : sidebar === 'icons' ? 58 : width;
  const sidebarLabel = ru ? 'Боковое меню' : 'Sidebar';


  const session = useSelector((state: any) => state.auth.session);
  // Установленные приложения: неустановленные скрываются из лаунчера/меню и
  // из шапки (их виджеты били бы в закрытые роуты).
  const { installed, isInstalled } = useInstalledApps();
  const menuItems = useMemo(
    () =>
      getVisibleMenuItems(
        session?.user_id?.role_ids || [],
        session?.user_id?.is_admin || false,
        session?.user_id?.workspace_id?.app_keys ?? null,
        installed,
      ),
    [
      session?.user_id?.role_ids,
      session?.user_id?.is_admin,
      session?.user_id?.workspace_id,
      installed,
    ],
  );

  // Виджеты шапки (уведомления из системного чата, чаты, звонилка) — часть
  // приложения «Общение». Пользователю, у которого его нет в РМ (например,
  // портальному из маркетплейса), их не показываем: их запросы упёрлись бы
  // в отказ доступа к чатам и коннекторам. Тот же хук гейтит бейджи панелей
  // формы (FormPanels).
  const hasApp = useHasWorkspaceApp();
  const hasCommunication = hasApp('communication');
  const headerActions = useHeaderActions();
  // Панель справа от модулей (LayoutAside, напр. студия): основная
  // область сужается, шапка остаётся открытой.
  const asideWidth = useLayoutAsideWidth();
  // Страница может свернуть шапку (открытый чат на телефоне). Устаревший
  // фронт — не сворачиваем: значок «!» в шапке должен быть виден.
  const outdated = useIsOutdated();
  const headerHidden = useLayoutHeaderHidden() && !outdated;

  const appLinks = menuItems.map(group => {
    const links = group.submenus?.flatMap(item =>
      item.type === 'category' ? item.submenus.map(child => child.to) : [item.to],
    ) ?? [];
    const firstPage = group.submenus?.find(item => item.type === 'simple');
    return { group, links, to: group.to ?? firstPage?.to ?? links[0] };
  });
  const sidebarLinks = new Map(appLinks.filter(app => app.to).map(app => [app.group.id, app]));
  const sidebarPrefs = useNavigationPreferences('fara-app-sidebar-order', [...sidebarLinks.keys()]);
  const appLabel = (group: MenuGroup) =>
    group.labelKey ? t(group.labelKey, { defaultValue: group.label }) : group.label;
  const matches = (to: string) => {
    const path = to.split('?')[0];
    return location.pathname === path || location.pathname.startsWith(path + '/');
  };
  const activeGroup: MenuGroup | null = appLinks.find(({ group, links }) =>
    (group.to && matches(group.to)) || links.some(matches),
  )?.group ?? null;
  const isInChat = matches('/chat');
  const chatSectionsInShell = isInChat && !workspace;
  const iconSidebar = workspace ? !workspaceExpanded : sidebar === 'icons';
  const workspaceLabel = ru ? 'Рабочая область' : 'Workspace';
  const orderPage = matchPath('/sales/:id/*', location.pathname);
  const fullWidthWorkspacePage = workspace && (
    matches(workspacePath) || /^\d+$/.test(orderPage?.params.id ?? '')
  );
  const workspaceItem: MenuGroup = {
    type: 'group', id: 'workspace', label: workspaceLabel, Icon: IconColumns2, to: workspacePath,
  };
  const sidebarVisibilityLabel = workspaceSidebarHidden
    ? (ru ? 'Показать сайдбар' : 'Show sidebar')
    : (ru ? 'Скрыть сайдбар' : 'Hide sidebar');
  const sidebarExpansionLabel = workspaceExpanded
    ? (ru ? 'Свернуть сайдбар' : 'Collapse sidebar')
    : (ru ? 'Развернуть сайдбар' : 'Expand sidebar');
  const brandMark = <span aria-hidden="true">F</span>;

  return (
    <ChatWebSocketProvider>
      <CallProvider>
        <NotificationListener />
        <AppShell
        layout={workspace ? 'alt' : 'default'}
        header={{ height: { base: 48, sm: 60 }, collapsed: headerHidden }}
        navbar={{
          width: sidebarWidth + (chatSectionsInShell ? 104 : 0),
          breakpoint: 'md',
          collapsed: { mobile: true, desktop: !sidebarWidth && !chatSectionsInShell },
        }}
        aside={{
          width: asideWidth ?? 0,
          breakpoint: 'sm',
          collapsed: { mobile: !asideWidth, desktop: !asideWidth },
        }}
        // Чат на мобильном — без полей: список и переписка во всю ширину.
        // Строкой, не 0: base = 0 Mantine пропускает (if (padding.base)),
        // и отступ под шапку у основной области пропадает.
        padding={fullWidthWorkspacePage ? '0px' : { base: isInChat ? '0px' : 'xs', sm: 'md' }}
        transitionDuration={resizing ? 0 : 200}
        transitionTimingFunction="ease">
        <AppShell.Header className={classes.header} data-fara-print={workspace ? 'header' : undefined}>
          {workspace && <FaraPrint />}
          <Flex className={workspace ? classes.workspaceHeader : undefined} align="center" h="100%" gap={{ base: 'xs', sm: 'md' }}>
            {/* Кнопка App Launcher */}
            <Group px="xs" gap="xs" wrap="nowrap" hiddenFrom={workspace ? 'md' : undefined}>
              {!workspace && sidebar === 'hidden' && (
                <ActionIcon visibleFrom="md" variant="default"
                  aria-label={ru ? 'Вернуть боковое меню' : 'Show sidebar'}
                  onClick={() => setSidebar('wide')}>
                  <IconLayoutSidebar size={21} />
                </ActionIcon>
              )}
              <AppLauncher
                compact={!workspace && !!usesAppDrawer}
                trigger={workspace ? brandMark : undefined}
                triggerClassName={workspace ? classes.workspaceBrand : undefined}
                items={usesAppDrawer ? [
                  ...(workspace ? [workspaceItem] : []),
                  { type: 'group', id: 'dashboard', label: homeLabel, Icon: IconHome, to: '/dashboard' },
                  ...menuItems,
                ] : menuItems}
                onSelectGroup={() => undefined}
              />
            </Group>

            {/* Логотип — скрываем на маленьких mobile чтобы дать место меню */}
            {!workspace && <Box
              visibleFrom="xs"
              style={{
                display: 'flex',
                alignItems: 'center',
                flexShrink: 1,
                minWidth: 0,
              }}>
              <Logo />
            </Box>}

            {/* Активное «Рабочее место» пользователя — бейдж, только desktop */}
            {!workspace && session?.user_id?.workspace_id?.name && (
              <Box visibleFrom="md" style={{ flexShrink: 0 }}>
                <Badge
                  variant="light"
                  color="gray"
                  radius="sm"
                  title={t('badge')}
                  style={{ textTransform: 'none' }}>
                  {session.user_id.workspace_id.name}
                </Badge>
              </Box>
            )}

            {workspace ? <>
              {workspaceSidebarHidden && (
                <Group gap="xs" wrap="nowrap" visibleFrom="md">
                  <AppLauncher items={[workspaceItem, ...menuItems]} onSelectGroup={() => undefined}
                    trigger={brandMark} triggerClassName={classes.workspaceBrand} />
                  <Tooltip label={sidebarVisibilityLabel}>
                    <ActionIcon size="lg" variant="default" aria-label={sidebarVisibilityLabel}
                      aria-expanded={false} onClick={() => setWorkspaceSidebarHidden(false)}>
                      <IconLayoutSidebar size={19} />
                    </ActionIcon>
                  </Tooltip>
                </Group>
              )}
              <WorkspaceSectionMenu
                key={activeGroup?.id}
                activeGroup={activeGroup}
                mobile={isMobile}
                compact={!!usesAppDrawer}
                search={<WorkspaceSearch groups={menuItems} />}
              />
            </> : <>
            <Box
              visibleFrom="md"
              style={{ flex: 1, overflow: 'hidden', minWidth: 0 }}>
              <HorizontalMenu activeGroup={activeGroup} />
            </Box>

            {/* Спейсер для mobile (когда нет HorizontalMenu) */}
            <Box hiddenFrom="md" style={{ flex: 1 }} />
            </>}

            {/* Правая часть */}
            <Group
              h="100%"
              px={{ base: 'xs', sm: 'md' }}
              gap={{ base: 4, sm: 'sm' } as any}
              style={{ flexShrink: 0 }}>
              {!workspace && <MobileSubmenuDrawer activeGroup={activeGroup} />}
              {/* Иконки модулей (registerHeaderAction): студия и т.п. */}
              {headerActions.map(([key, Action]) => (
                <Action key={key} />
              ))}
              {/* В шапке — только то, что сообщает о СОБЫТИЯХ: активности,
                  чаты, звонки. Тема и документация переехали в меню
                  пользователя: они нужны редко и не требуют внимания. */}
              {hasCommunication && (
                <>
                  {isInstalled('activity') && (
                    <Box visibleFrom="lg">
                      <ActivityNotification />
                    </Box>
                  )}
                  <ChatNotification />
                  {/* Звонилка: лист в шапке и под своей границей ошибок —
                      упасть может только она сама, история и карточки живут
                      на бэкенде. Её конфиг отдаёт телефония (chat_phone) —
                      без неё не рисуем. */}
                  {isInstalled('chat_phone') && (
                    <SipErrorBoundary>
                      <SipPhoneButton />
                    </SipErrorBoundary>
                  )}
                </>
              )}
              {outdated && <AppVersionBanner compact={!!isMobile} />}
              <UserMenu />
            </Group>
          </Flex>
        </AppShell.Header>

        {(!workspace || !workspaceSidebarHidden) && <AppShell.Navbar visibleFrom={workspace ? 'md' : undefined}
          className={workspace ? classes.workspaceNavbar : undefined} data-fara-print={workspace ? 'sidebar' : undefined}>
          {workspace && <FaraPrint count={8} />}
          <Flex h="100%" style={{ minHeight: 0 }}>
            {sidebarWidth > 0 && (
              <Flex direction="column" pos="relative" w={sidebarWidth} style={{ flexShrink: 0, minHeight: 0 }}>
                {workspace && (
                  <Group justify="center" h={60} className={classes.workspaceRailTop}>
                    <AppLauncher items={[workspaceItem, ...menuItems]} onSelectGroup={() => undefined}
                      trigger={workspaceExpanded ? <Logo /> : brandMark}
                      triggerClassName={workspaceExpanded ? classes.workspaceWordmark : classes.workspaceBrand} />
                  </Group>
                )}
                <ScrollArea p="xs" style={{ flex: 1, minHeight: 0 }}>
                  <Stack component="nav" gap={4} aria-label={sidebarLabel} className={workspace && iconSidebar ? classes.workspaceIcons : undefined}>
                    {workspace && (
                      <Tooltip label={workspaceLabel} position="right" disabled={!iconSidebar}>
                        <NavLink component={Link} to={workspacePath} active={matches(workspacePath)}
                          aria-label={workspaceLabel} label={iconSidebar ? undefined : workspaceLabel}
                          variant="filled" mih={40} style={{ borderRadius: 'var(--mantine-radius-md)' }}
                          leftSection={<IconColumns2 size={20} />} />
                      </Tooltip>
                    )}
                    <Tooltip label={homeLabel} position="right" disabled={!iconSidebar}>
                      <NavLink component={Link} to="/dashboard" aria-label={homeLabel}
                        variant="filled" mih={40} style={{ borderRadius: 'var(--mantine-radius-md)' }}
                        label={iconSidebar ? undefined : homeLabel}
                        leftSection={<IconHome size={20} />} active={matches('/dashboard')} />
                    </Tooltip>
                    {sidebarPrefs.order.filter(id => !sidebarPrefs.hidden.includes(id)).map(id => {
                      const { group, to } = sidebarLinks.get(id)!;
                      if (!to) return null;
                      const label = appLabel(group);
                      return (
                        <Tooltip key={group.id} label={label} position="right" disabled={!iconSidebar}>
                          <NavLink component={Link} to={to} aria-label={label}
                            variant="filled" mih={40} style={{ borderRadius: 'var(--mantine-radius-md)' }}
                            label={iconSidebar ? undefined : label}
                            leftSection={<group.Icon size={20} />} active={activeGroup?.id === group.id} />
                        </Tooltip>
                      );
                    })}
                  </Stack>
                </ScrollArea>
                {workspace && (
                  <Box component="footer">
                    <Divider />
                    <Flex p="xs" gap="xs" align="center" justify="center"
                      direction={workspaceExpanded ? 'row' : 'column'}>
                      <Tooltip label={sidebarExpansionLabel} position={workspaceExpanded ? 'top' : 'right'}>
                        <ActionIcon size="lg" variant="default" aria-label={sidebarExpansionLabel}
                          aria-expanded={workspaceExpanded}
                          onClick={() => setWorkspaceExpanded(value => !value)}>
                          {workspaceExpanded ? <IconChevronLeft size={18} /> : <IconChevronRight size={18} />}
                        </ActionIcon>
                      </Tooltip>
                      <Tooltip label={sidebarVisibilityLabel} position={workspaceExpanded ? 'top' : 'right'}>
                        <ActionIcon size="lg" variant="default" aria-label={sidebarVisibilityLabel}
                          aria-expanded onClick={() => setWorkspaceSidebarHidden(true)}>
                          <IconLayoutSidebarFilled size={19} />
                        </ActionIcon>
                      </Tooltip>
                    </Flex>
                  </Box>
                )}
                {!workspace && <Box component="footer">
                  <Divider />
                  <Group p="xs" gap="xs" wrap="nowrap" justify={sidebar === 'icons' ? 'center' : 'space-between'}>
                    <Menu position="top-start" floatingStrategy="fixed" withinPortal>
                      <Menu.Target>
                        {sidebar === 'icons' ? (
                          <ActionIcon variant="default" size="md" aria-label={sidebarLabel}>
                            <IconLayoutSidebar size={18} />
                          </ActionIcon>
                        ) : (
                          <Button variant="default" size="xs" leftSection={<IconLayoutSidebar size={16} />}>
                            {sidebarLabel}
                          </Button>
                        )}
                      </Menu.Target>
                      <Menu.Dropdown>
                        {sidebarLinks.size > 0 && (
                          <Menu.Item leftSection={<IconPencil size={16} />}
                            onClick={() => setSidebarEditorOpen(true)}>
                            {ru ? 'Изменить приложения' : 'Edit applications'}
                          </Menu.Item>
                        )}
                        <Menu.Item leftSection={sidebar === 'wide' ? <IconCheck size={16} /> : undefined}
                          onClick={() => setSidebar('wide')}>{ru ? 'Показать полностью' : 'Expand'}</Menu.Item>
                        <Menu.Item leftSection={sidebar === 'icons' ? <IconCheck size={16} /> : undefined}
                          onClick={() => setSidebar('icons')}>{ru ? 'Только иконки' : 'Icons only'}</Menu.Item>
                        <Menu.Item onClick={() => setSidebar('hidden')}>{ru ? 'Скрыть' : 'Hide'}</Menu.Item>
                      </Menu.Dropdown>
                    </Menu>
                    {sidebar === 'wide' && (
                      <Tooltip label={ru ? 'Свернуть до иконок' : 'Collapse to icons'}>
                        <ActionIcon variant="default" size="md"
                          aria-label={ru ? 'Свернуть до иконок' : 'Collapse to icons'}
                          onClick={() => setSidebar('icons')}>
                          <IconChevronLeft size={18} />
                        </ActionIcon>
                      </Tooltip>
                    )}
                  </Group>
                </Box>}
                {!workspace && sidebar === 'wide' && (
                  <div className={classes.resizeHandle} role="separator" tabIndex={0}
                    aria-label={ru ? 'Ширина бокового меню' : 'Sidebar width'}
                    aria-orientation="vertical" aria-valuemin={160} aria-valuemax={320} aria-valuenow={width}
                    onPointerDown={event => {
                      event.currentTarget.setPointerCapture(event.pointerId);
                      setResizing(true);
                    }}
                    onPointerMove={event => {
                      if (event.currentTarget.hasPointerCapture(event.pointerId)) {
                        resize(event.clientX - (event.currentTarget.parentElement?.getBoundingClientRect().left ?? 0));
                      }
                    }}
                    onLostPointerCapture={() => setResizing(false)}
                    onKeyDown={event => {
                      if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
                        event.preventDefault();
                        resize(width + (event.key === 'ArrowLeft' ? -10 : 10));
                      }
                    }}
                  />
                )}
              </Flex>
            )}
            {chatSectionsInShell && <Box w={104} p="xs" style={{ minHeight: 0 }}><ChatSections /></Box>}
          </Flex>
        </AppShell.Navbar>}

        <AppShell.Main className={classes.main} data-fara-print={workspace ? 'main' : undefined}>
          {workspace && <FaraPrint count={12} />}
          <FaraRouters
            workspaceEnabled={workspace}
            workspaceModels={appLinks.flatMap(({ links }) => links.map(link => link.split('?')[0].slice(1)))}
            dashboard={<Dashboard paths={appLinks.flatMap(({ to, links }) => to ? [to, ...links] : links)} />}
          />
        </AppShell.Main>

        {/* Сюда порталом рендерит LayoutAside; закрытая — нулевой
            ширины, без рамки */}
        <AppShell.Aside ref={setLayoutAsideNode} withBorder={!!asideWidth} />

      </AppShell>
      {sidebarEditorOpen && (
        <NavigationOrderModal
          title={ru ? 'Приложения в боковом меню' : 'Sidebar applications'}
          hint={ru ? 'Перетащите приложения и скройте ненужные.' : 'Drag applications into order and hide any you do not need.'}
          items={sidebarPrefs.order.map(id => {
            const { group } = sidebarLinks.get(id)!;
            return { id, label: appLabel(group), icon: <group.Icon size={18} /> };
          })}
          hidden={sidebarPrefs.hidden}
          onClose={() => setSidebarEditorOpen(false)}
          onSave={(order, hidden) => {
            sidebarPrefs.savePreferences(order, hidden);
            setSidebarEditorOpen(false);
          }}
        />
      )}
      <CallWidget />
      {/* Карточка разговора телефонии — прилетает по WS на любом экране. */}
      <IncomingCallCard />
      </CallProvider>
    </ChatWebSocketProvider>
  );
}

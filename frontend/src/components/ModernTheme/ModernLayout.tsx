import { useMemo } from 'react';
import { AppShell, Badge, Box, Flex, Group, ActionIcon } from '@mantine/core';
import { useLocation } from 'react-router-dom';
import { useMediaQuery } from '@mantine/hooks';
import { IconLayoutSidebar } from '@tabler/icons-react';

import FaraRouters from '@/route/Routers';
import Logo from '@/components/Logo';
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
import { AppLauncher } from './AppLauncher';
import { HorizontalMenu } from './HorizontalMenu';
import { MobileSubmenuDrawer } from './MobileSubmenuDrawer';
import { AppSidebar, useSidebarPreferences } from './AppSidebar';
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
  const isMobile = useMediaQuery('(max-width: 768px)');
  const usesAppDrawer = useMediaQuery('(width < 62em)');
  const { t, i18n } = useTranslation('workspace');
  const ru = i18n.language.startsWith('ru');

  const {
    sidebar,
    sidebarWidth,
    width,
    resizing,
    setResizing,
    setDragWidth,
    saveSidebarPrefs,
  } = useSidebarPreferences(!!usesAppDrawer);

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
    const links =
      group.submenus?.flatMap(item =>
        item.type === 'category'
          ? item.submenus.map(child => child.to)
          : [item.to],
      ) ?? [];
    return { group, links, to: group.to ?? links[0] };
  });

  const matches = (to: string) => {
    const path = to.split('?')[0];
    return (
      location.pathname === path || location.pathname.startsWith(path + '/')
    );
  };

  const activeGroup: MenuGroup | null =
    appLinks.find(
      ({ group, links }) =>
        (group.to && matches(group.to)) || links.some(matches),
    )?.group ?? null;

  const isInChat = matches('/chat');
  const hasNavbar = sidebarWidth > 0 || isInChat;

  return (
    <ChatWebSocketProvider>
      <CallProvider>
        <NotificationListener />
        <AppShell
          header={{ height: { base: 48, sm: 60 }, collapsed: headerHidden }}
          navbar={{
            width: sidebarWidth + (isInChat ? 104 : 0),
            breakpoint: 'md',
            collapsed: { mobile: true, desktop: !hasNavbar },
          }}
          aside={{
            width: asideWidth ?? 0,
            breakpoint: 'sm',
            collapsed: { mobile: !asideWidth, desktop: !asideWidth },
          }}
          // Чат на мобильном — без полей: список и переписка во всю ширину.
          // Строкой, не 0: base = 0 Mantine пропускает (if (padding.base)),
          // и отступ под шапку у основной области пропадает.
          padding={{ base: isInChat ? '0px' : 'xs', sm: 'md' }}
          transitionDuration={resizing ? 0 : 200}
          transitionTimingFunction="ease">
          <AppShell.Header className={classes.header}>
            <Flex align="center" h="100%" gap={{ base: 'xs', sm: 'md' }}>
              {/* Кнопка App Launcher */}
              <Group px="xs" gap="xs" wrap="nowrap">
                {sidebar === 'hidden' && (
                  <ActionIcon
                    visibleFrom="md"
                    variant="default"
                    aria-label={ru ? 'Вернуть боковое меню' : 'Show sidebar'}
                    onClick={() => saveSidebarPrefs('wide')}>
                    <IconLayoutSidebar size={21} />
                  </ActionIcon>
                )}
                <AppLauncher
                  compact={!!usesAppDrawer}
                  items={menuItems}
                  onSelectGroup={() => undefined}
                />
              </Group>

              {/* Логотип — скрываем на маленьких mobile чтобы дать место меню */}
              <Box
                visibleFrom="xs"
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  flexShrink: 1,
                  minWidth: 0,
                }}>
                <Logo />
              </Box>

              {/* Активное «Рабочее место» пользователя — бейдж, только desktop */}
              {session?.user_id?.workspace_id?.name && (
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

              {/* Горизонтальное меню — только tablet+ */}
              <Box
                visibleFrom="md"
                style={{ flex: 1, overflow: 'hidden', minWidth: 0 }}>
                <HorizontalMenu activeGroup={activeGroup} />
              </Box>

              {/* Спейсер для mobile (когда нет HorizontalMenu) */}
              <Box hiddenFrom="md" style={{ flex: 1 }} />

              {/* Правая часть */}
              <Group
                h="100%"
                px={{ base: 'xs', sm: 'md' }}
                gap={{ base: 4, sm: 'sm' } as any}
                style={{ flexShrink: 0 }}>
                <Box hiddenFrom="md">
                  <MobileSubmenuDrawer activeGroup={activeGroup} />
                </Box>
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

          {hasNavbar && (
            <AppShell.Navbar
              withBorder={sidebarWidth > 0}
              className={
                !sidebarWidth && isInChat ? classes.chatNavbar : undefined
              }>
              <Flex h="100%" style={{ minHeight: 0 }}>
                {sidebarWidth > 0 && (
                  <AppSidebar
                    sidebar={sidebar}
                    width={width}
                    appLinks={appLinks}
                    activeGroup={activeGroup}
                    onSavePrefs={saveSidebarPrefs}
                    onResizingChange={setResizing}
                    onDragWidthChange={setDragWidth}
                  />
                )}
                {isInChat && (
                  <Box
                    w={104}
                    p={!sidebarWidth ? 0 : 'xs'}
                    style={{ minHeight: 0 }}>
                    <ChatSections />
                  </Box>
                )}
              </Flex>
            </AppShell.Navbar>
          )}

          <AppShell.Main className={classes.main}>
            <FaraRouters />
          </AppShell.Main>

          {/* Сюда порталом рендерит LayoutAside; закрытая — нулевой
              ширины, без рамки */}
          <AppShell.Aside ref={setLayoutAsideNode} withBorder={!!asideWidth} />
        </AppShell>
        <CallWidget />
        {/* Карточка разговора телефонии — прилетает по WS на любом экране. */}
        <IncomingCallCard />
      </CallProvider>
    </ChatWebSocketProvider>
  );
}

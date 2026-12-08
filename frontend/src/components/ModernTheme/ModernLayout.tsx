import { useState, useEffect, useMemo } from 'react';
import { AppShell, Badge, Box, Flex, Group, ActionIcon } from '@mantine/core';
import { useLocation } from 'react-router-dom';
import { useElementSize, useLocalStorage, useMediaQuery } from '@mantine/hooks';
import { IconChevronLeft, IconChevronRight, IconHome, IconLayoutSidebar } from '@tabler/icons-react';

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
import { SectionNavigation } from './SectionNavigation';
import { SectionSearch } from './SectionSearch';
import { DesignSidebar, brandMark } from './DesignSidebar';
import { FaraPrint } from './FaraPrint';
import { HorizontalMenu } from './HorizontalMenu';
import { MobileSubmenuDrawer } from './MobileSubmenuDrawer';
import { useNewDesign } from './ThemeContext';
import { ChatSections } from '@/fara_chat/components/ChatSections';
import classes from './ModernLayout.module.css';
import { useSelector } from 'react-redux';
import { useTranslation } from 'react-i18next';
import type { MenuGroup } from '@config/menuData';
import { getVisibleMenuItems } from '@config/menuData';
import { useInstalledApps } from '@/hooks/useInstalledApps';
import { useHasWorkspaceApp } from '@/hooks/useWorkspaceApps';

export function ModernLayout() {
  const [activeGroup, setActiveGroup] = useState<MenuGroup | null>(null);
  const [chatSidebarCollapsed, setChatSidebarCollapsed] = useState(false);
  const location = useLocation();
  const isMobile = useMediaQuery('(max-width: 768px)');
  const newDesign = useNewDesign();
  const { ref: navigationRef, width: navigationWidth } = useElementSize<HTMLDivElement>();
  const [sidebar, setSidebar] = useLocalStorage<'icons' | 'expanded' | 'hidden'>({
    key: 'fara-new-design-sidebar',
    defaultValue: 'icons',
    getInitialValueInEffect: false,
  });
  const { t, i18n } = useTranslation('workspace');
  const ru = i18n.language.startsWith('ru');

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

  // Определяем активную группу по текущему URL
  useEffect(() => {
    const currentPath = location.pathname;
    const matches = (path: string) => currentPath === path || currentPath.startsWith(path + '/');

    // Находим группу, которая содержит текущий путь
    for (const group of menuItems) {
      if (group.to && matches(group.to)) {
        setActiveGroup(group);
        return;
      }
      if (group.submenus) {
        for (const submenu of group.submenus) {
          if (
            'to' in submenu &&
            matches(submenu.to.split('?')[0])
          ) {
            setActiveGroup(group);
            return;
          }
          if ('submenus' in submenu) {
            for (const sub of submenu.submenus) {
              if (matches(sub.to.split('?')[0])) {
                setActiveGroup(group);
                return;
              }
            }
          }
        }
      }
    }
    setActiveGroup(null);
  }, [location.pathname, menuItems]);

  // Проверяем, находимся ли мы в чате (нужен боковой sidebar).
  //
  // Сравнение точное, а не по префиксу: под startsWith('/chat') попадали и
  // справочники — /chat_connector, /chat_folder, /chat_external_*. Из-за
  // этого сайдбар с чатами оставался на одних пунктах меню настроек и
  // пропадал на других (например на «Релее звонков») — соседние страницы
  // одного раздела вели себя по-разному.
  const isInChat =
    location.pathname === '/chat' || location.pathname.startsWith('/chat/');

  // Карточка квадратов (76px + место под полосу прокрутки) и отступ слева —
  // как у основной области, чтобы она шла вровень со списком чатов.
  const legacyChatSidebar = isInChat && !newDesign;
  const designSidebarWidth = sidebar === 'expanded' ? 200 : 64;
  const designLauncherItems: MenuGroup[] = [
    { type: 'group', id: 'dashboard', label: ru ? 'Главная' : 'Home', Icon: IconHome, to: '/dashboard' },
    ...menuItems,
  ];
  const showSidebarLabel = ru ? 'Показать сайдбар' : 'Show sidebar';
  const chatNavbarWidth = chatSidebarCollapsed ? 0 : 116;

  // На мобильном AppShell.Navbar (квадраты разделов) всегда скрыт — там
  // квадраты полосой над списком чатов (ChatList).
  const mobileNavbarCollapsed = !!isMobile || chatSidebarCollapsed;

  return (
    <ChatWebSocketProvider>
      <CallProvider>
        <NotificationListener />
        <AppShell
        layout={newDesign ? 'alt' : 'default'}
        header={{ height: { base: 48, sm: 60 }, collapsed: headerHidden }}
        navbar={
          newDesign ? {
            width: designSidebarWidth,
            breakpoint: 'md',
            collapsed: { mobile: true, desktop: sidebar === 'hidden' },
          } : legacyChatSidebar
            ? {
                width: chatNavbarWidth,
                breakpoint: 'sm',
                collapsed: {
                  mobile: mobileNavbarCollapsed,
                  desktop: chatSidebarCollapsed,
                },
              }
            : undefined
        }
        aside={{
          width: asideWidth ?? 0,
          breakpoint: 'sm',
          collapsed: { mobile: !asideWidth, desktop: !asideWidth },
        }}
        // Чат на мобильном — без полей: список и переписка во всю ширину.
        // Строкой, не 0: base = 0 Mantine пропускает (if (padding.base)),
        // и отступ под шапку у основной области пропадает.
        padding={{ base: isInChat ? '0px' : 'xs', sm: 'md' }}
        transitionDuration={200}
        transitionTimingFunction="ease">
        <AppShell.Header className={classes.header} data-fara-print={newDesign ? 'header' : undefined}>
          {newDesign && <FaraPrint />}
          <Flex className={newDesign ? classes.designHeader : undefined} align="center" h="100%" gap={{ base: 'xs', sm: 'md' }}>
            {newDesign ? (
              <>
                <Group px="xs" gap={4} wrap="nowrap" hiddenFrom={sidebar === 'hidden' ? undefined : 'md'}>
                  <AppLauncher items={designLauncherItems} trigger={brandMark} triggerClassName={classes.brandMark} />
                  {sidebar === 'hidden' && (
                    <ActionIcon visibleFrom="md" size="lg" variant="default" aria-label={showSidebarLabel}
                      onClick={() => setSidebar('icons')}>
                      <IconLayoutSidebar size={19} />
                    </ActionIcon>
                  )}
                </Group>
                <Flex align="center" gap="xs" wrap="nowrap" style={{ flex: 1, minWidth: 0 }}>
                  <SectionSearch groups={menuItems} />
                  <Box ref={navigationRef} style={{ flex: 1, minWidth: 0 }}>
                    <SectionNavigation key={activeGroup?.id} activeGroup={activeGroup}
                      mobile={!!isMobile} compact={navigationWidth < 490} />
                  </Box>
                </Flex>
              </>
            ) : <>
            {/* Кнопка App Launcher */}
            <Group px={{ base: 'xs', sm: 'md' }}>
              <AppLauncher items={menuItems} onSelectGroup={setActiveGroup} />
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

            <Box visibleFrom="md" style={{ flex: 1, overflow: 'hidden', minWidth: 0 }}>
              <HorizontalMenu activeGroup={activeGroup} />
            </Box>
            <Box hiddenFrom="md" style={{ flex: 1 }} />
            </>}

            {/* Правая часть */}
            <Group
              h="100%"
              px={{ base: 'xs', sm: 'md' }}
              gap={{ base: 4, sm: 'sm' } as any}
              style={{ flexShrink: 0 }}>
              {!newDesign && <Box hiddenFrom="md"><MobileSubmenuDrawer activeGroup={activeGroup} /></Box>}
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

        {newDesign && sidebar !== 'hidden' && (
          <AppShell.Navbar visibleFrom="md" className={classes.designNavbar} data-fara-print="sidebar">
            <DesignSidebar items={menuItems} activeGroup={activeGroup} isHome={location.pathname === '/dashboard'}
              expanded={sidebar === 'expanded'}
              onExpand={() => setSidebar(sidebar === 'expanded' ? 'icons' : 'expanded')}
              onHide={() => setSidebar('hidden')} />
          </AppShell.Navbar>
        )}

        {legacyChatSidebar && (
          <>
            <AppShell.Navbar withBorder={false} className={classes.chatNavbar}>
              <ChatSections />
            </AppShell.Navbar>

            {/* Кнопка сворачивания сайдбара — только desktop */}
            <Box visibleFrom="sm">
              <ActionIcon
                className={classes.collapseButton}
                variant="default"
                size="sm"
                radius="xl"
                onClick={() => setChatSidebarCollapsed(!chatSidebarCollapsed)}
                style={{
                  // Посередине зазора между квадратами и списком.
                  left: chatSidebarCollapsed ? 4 : chatNavbarWidth - 4,
                }}>
                {chatSidebarCollapsed ? (
                  <IconChevronRight size={14} />
                ) : (
                  <IconChevronLeft size={14} />
                )}
              </ActionIcon>
            </Box>
          </>
        )}

        <AppShell.Main className={classes.main} data-fara-print={newDesign ? 'main' : undefined}>
          {newDesign && <FaraPrint count={12} />}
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

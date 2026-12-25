import { useEffect, useMemo, useState } from 'react';
import {
  Avatar,
  Group,
  Menu,
  Text,
  UnstyledButton,
  Image,
  Box,
  useComputedColorScheme,
  useMantineColorScheme,
} from '@mantine/core';
import {
  IconChevronDown,
  IconChevronRight,
  IconLogout,
  IconUser,
  IconLayout,
  IconLayoutSidebar,
  IconLayoutNavbar,
  IconBell,
  IconBellOff,
  IconVolume,
  IconVolumeOff,
  IconBellRinging,
  IconBook,
  IconMoon,
  IconSun,
} from '@tabler/icons-react';
import { useDispatch, useSelector } from 'react-redux';
import { useNavigate, useLocation } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useDisclosure, useMediaQuery } from '@mantine/hooks';
import { DocsDrawer } from '@/components/Docs/DocsDrawer';
import { resolveDocKey } from '@/components/Docs/docsIndex';
import { logOut, storeSession, selectCurrentSession } from '@/slices/authSlice';
import { authApi, useLogoutMutation } from '@/services/auth/auth';
import { attachmentPreviewUrl } from '@/utils/attachmentUrls';
import {
  useReadQuery,
  useSearchQuery,
  useUpdateMutation,
} from '@/services/api/crudApi';
import { flags } from '@/assets/flags';
import { useLayoutTheme } from '@/components/ModernTheme';
import { usePushNotifications } from '@/hooks/usePushNotifications';
import { useGetPublicConfigQuery } from '@/services/config/config';
import type { SidebarMode } from '@/components/ModernTheme/AppSidebar';
import classes from './UserMenu.module.css';

interface Language {
  id: number;
  code: string;
  name: string;
  flag: string;
  active: boolean;
}

const getFlag = (code: string): string => {
  return flags[code.toLowerCase()] || flags['us'];
};

const FALLBACK_LANGUAGES: Language[] = [
  { id: 1, code: 'en', name: 'English', flag: 'us', active: true },
  { id: 2, code: 'ru', name: 'Русский', flag: 'ru', active: true },
];

function UserMenu() {
  const { i18n, t } = useTranslation();
  const dispatch = useDispatch();
  const [triggerLogout] = useLogoutMutation();
  const navigate = useNavigate();
  const session = useSelector(selectCurrentSession);
  const [avatarSrc, setAvatarSrc] = useState<string | null>(null);

  const { data: publicConfig } = useGetPublicConfigQuery();

  // Тема layout
  const { layoutTheme, setLayoutTheme } = useLayoutTheme();
  // ВРЕМЕННО: классическая тема (ProtectedLayout) скрыта у всех — Layout.tsx
  // рендерит только modern, поэтому переключатель темы прячем (иначе «мёртвая»
  // кнопка). Возврат: true + вернуть ветку classic в Layout.tsx.
  const SHOW_LAYOUT_THEME_SWITCHER = false;

  const uid = session?.user_id?.id;

  const { data: userData } = useReadQuery(
    {
      model: 'users',
      id: uid ?? 0,
      fields: [
        'id',
        'name',
        'image',
        'lang_id',
        'notification_popup',
        'notification_sound',
        'ui_preferences',
      ],
    },
    { skip: !uid },
  );

  const { data: languagesData } = useSearchQuery({
    model: 'language',
    filter: [['active', '=', true]],
    fields: ['id', 'code', 'name', 'flag', 'active'],
    sort: 'code',
    order: 'asc',
  });

  const [updateUser] = useUpdateMutation();

  const user = userData?.data;
  const userName = user?.name ?? t('common:user', 'Пользователь');
  const imageId = user?.image?.id;
  const userLangId = user?.lang_id?.id;

  const allPrefs = useMemo(() => {
    const src = user?.ui_preferences ?? session?.user_id?.ui_preferences;
    return src && typeof src === 'object' && !Array.isArray(src)
      ? (src as Record<string, any>)
      : {};
  }, [user?.ui_preferences, session?.user_id?.ui_preferences]);

  const sidebarMode: SidebarMode = allPrefs.sidebar?.mode ?? 'off';

  // Синхронизируем свежие ui_preferences из ответа /read в Redux-сессию,
  // чтобы useSidebarPreferences видел актуальные настройки при первом входе.
  useEffect(() => {
    if (!user?.ui_preferences || !session) return;
    if (
      JSON.stringify(user.ui_preferences) !==
      JSON.stringify(session.user_id?.ui_preferences)
    ) {
      dispatch(
        storeSession({
          session: {
            ...session,
            user_id: {
              ...session.user_id,
              ui_preferences: user.ui_preferences,
            },
          },
        }),
      );
    }
  }, [user?.ui_preferences, session, dispatch]);

  const apiLanguages = (languagesData?.data as Language[]) || [];
  const languages = apiLanguages.length > 0 ? apiLanguages : FALLBACK_LANGUAGES;
  const activeCode = i18n.resolvedLanguage || 'ru';

  const userLang = languages.find(lang => lang.id === userLangId);
  const currentLang =
    userLang ||
    languages.find(lang => lang.code === activeCode) ||
    languages[0];

  useEffect(() => {
    if (userLang && userLang.code !== activeCode) {
      i18n.changeLanguage(userLang.code);
    }
  }, [userLang, activeCode, i18n]);

  useEffect(() => {
    setAvatarSrc(null);
    if (!imageId) return;

    setAvatarSrc(attachmentPreviewUrl(imageId, 50, 50));
  }, [imageId]);

  const handleLogout = async () => {
    try {
      await triggerLogout().unwrap(); // Запрос на сервер
    } finally {
      // В любом случае чистим локальные данные
      dispatch(authApi.util.resetApiState());
      dispatch(logOut());
    }
  };

  const handleProfile = () => {
    if (!uid) return;
    // Полная карточка /users/{id} — форма для сотрудников: роли, команды,
    // контакты, «Рабочее место». Пользователю без base_user (портальному из
    // маркетплейса) эти связи закрыты, и generic-форма падает целиком на
    // первой же из них — ему лёгкая страница профиля.
    const isStaff =
      !!session.user_id.is_admin ||
      (session.user_id.role_ids || []).some(role => role.code === 'base_user');
    navigate(isStaff ? `/users/${uid}` : '/profile');
  };

  const handleLanguageChange = async (lang: Language) => {
    await i18n.changeLanguage(lang.code);

    if (uid) {
      try {
        await updateUser({
          model: 'users',
          id: uid,
          values: { lang_id: lang.id },
        });
      } catch (e) {
        // Ignore
      }
    }
  };

  const handleLayoutThemeChange = async (theme: 'classic' | 'modern') => {
    // Сначала сохраняем в БД, потом переключаем UI.
    // При смене темы layout перемонтируется → async код прервётся,
    // поэтому updateUser должен завершиться ДО setLayoutTheme.
    if (uid) {
      try {
        await updateUser({
          model: 'users',
          id: uid,
          values: { layout_theme: theme },
        });
      } catch (e) {
        // БД не обновилась — не переключаем тему
        return;
      }
    }
    // Обновляем session в redux + localStorage чтобы F5 сразу показал правильную тему
    if (session) {
      dispatch(
        storeSession({
          session: {
            ...session,
            user_id: { ...session.user_id, layout_theme: theme },
          },
        }),
      );
    }
    setLayoutTheme(theme);
  };

  const handleSidebarModeChange = async (mode: SidebarMode) => {
    if (!uid) return;
    const nextPrefs = {
      ...allPrefs,
      sidebar: {
        ...(allPrefs.sidebar && typeof allPrefs.sidebar === 'object'
          ? allPrefs.sidebar
          : {}),
        mode,
      },
    };

    try {
      await updateUser({
        model: 'users',
        id: uid,
        values: { ui_preferences: nextPrefs },
      }).unwrap();

      if (session) {
        dispatch(
          storeSession({
            session: {
              ...session,
              user_id: { ...session.user_id, ui_preferences: nextPrefs },
            },
          }),
        );
      }
    } catch (e) {
      // Ignore
    }
  };

  const notificationPopup = user?.notification_popup ?? true;
  const notificationSound = user?.notification_sound ?? true;

  // Web Push
  const push = usePushNotifications();

  const handleTogglePopup = async () => {
    if (uid) {
      try {
        await updateUser({
          model: 'users',
          id: uid,
          values: { notification_popup: !notificationPopup },
        });
      } catch (e) {
        // Ignore
      }
    }
  };

  const handleToggleSound = async () => {
    if (uid) {
      try {
        await updateUser({
          model: 'users',
          id: uid,
          values: { notification_sound: !notificationSound },
        });
      } catch (e) {
        // Ignore
      }
    }
  };

  // Тема и панель документации — пункты меню, а не иконки в шапке.
  const { setColorScheme } = useMantineColorScheme();
  const isDark = useComputedColorScheme('light') === 'dark';
  const [docsOpened, { open: openDocs, close: closeDocs }] =
    useDisclosure(false);
  const docsLocation = useLocation();
  const { key: docKey, exact: docExact } = resolveDocKey(docsLocation.pathname);

  // На touch-устройствах hover на вложенных меню не работает — используем click
  const isTouchDevice = useMediaQuery('(hover: none)');
  const subMenuTrigger = isTouchDevice
    ? ('click' as const)
    : ('click-hover' as const);

  const sidebarOptions: { value: SidebarMode; label: string }[] = [
    { value: 'off', label: t('common:sidebarOff', 'Выключено') },
    {
      value: 'wide',
      label: t('common:sidebarWide', 'Включено (развёрнуто)'),
    },
    {
      value: 'icons',
      label: t('common:sidebarIcons', 'Включено (иконки)'),
    },
    {
      value: 'hidden',
      label: t('common:sidebarHidden', 'Включено (скрыто)'),
    },
  ];

  return (
    <Menu
      width={200}
      position="bottom-end"
      transitionProps={{ transition: 'pop-top-right' }}
      withinPortal
      shadow="md">
      <Menu.Target>
        <UnstyledButton className={classes.user}>
          <Group gap={7}>
            <Avatar
              src={avatarSrc}
              alt={userName}
              radius="xl"
              size={32}
              color="blue">
              {!avatarSrc && userName.charAt(0).toUpperCase()}
            </Avatar>
            <Text fw={500} size="sm" lh={1} mr={3} visibleFrom="sm">
              {userName}
            </Text>
            <IconChevronDown style={{ width: 14, height: 14 }} stroke={1.5} />
          </Group>
        </UnstyledButton>
      </Menu.Target>

      <Menu.Dropdown>
        {/* Профиль */}
        <Menu.Item
          leftSection={
            <IconUser style={{ width: 16, height: 16 }} stroke={1.5} />
          }
          onClick={handleProfile}>
          {t('common:myProfile', 'Мой профиль')}
        </Menu.Item>

        {/* Язык - подменю */}
        <Menu
          trigger={subMenuTrigger}
          position="left-start"
          offset={2}
          withinPortal
          shadow="md">
          <Menu.Target>
            <Box>
              <Menu.Item
                rightSection={
                  <Group gap={6}>
                    <Image
                      src={getFlag(currentLang?.flag || 'us')}
                      w={18}
                      h={13}
                      radius={2}
                    />
                    <IconChevronRight
                      style={{ width: 14, height: 14 }}
                      stroke={1.5}
                    />
                  </Group>
                }>
                {t('common:language', 'Язык')}
              </Menu.Item>
            </Box>
          </Menu.Target>
          <Menu.Dropdown>
            {languages.map(lang => (
              <Menu.Item
                key={lang.code}
                leftSection={
                  <Image src={getFlag(lang.flag)} w={20} h={15} radius={2} />
                }
                onClick={() => handleLanguageChange(lang)}
                className={
                  lang.code === currentLang?.code
                    ? classes.activeItem
                    : undefined
                }>
                {lang.name}
              </Menu.Item>
            ))}
          </Menu.Dropdown>
        </Menu>

        {/* Боковое меню - подменю (только на десктопе/планшетах) */}
        <Box visibleFrom="md">
          <Menu
            trigger={subMenuTrigger}
            position="left-start"
            offset={2}
            withinPortal
            shadow="md">
            <Menu.Target>
              <Box>
                <Menu.Item
                  leftSection={
                    <IconLayoutSidebar
                      style={{ width: 16, height: 16 }}
                      stroke={1.5}
                    />
                  }
                  rightSection={
                    <IconChevronRight
                      style={{ width: 14, height: 14 }}
                      stroke={1.5}
                    />
                  }>
                  {t('common:sidebar', 'Боковое меню')}
                </Menu.Item>
              </Box>
            </Menu.Target>
            <Menu.Dropdown>
              {sidebarOptions.map(option => (
                <Menu.Item
                  key={option.value}
                  onClick={() => handleSidebarModeChange(option.value)}
                  className={
                    sidebarMode === option.value
                      ? classes.activeItem
                      : undefined
                  }>
                  {option.label}
                  {sidebarMode === option.value ? ' ✓' : ''}
                </Menu.Item>
              ))}
            </Menu.Dropdown>
          </Menu>
        </Box>

        {/* Тема интерфейса — подменю. ВРЕМЕННО СКРЫТО (см. флаг выше). */}
        {SHOW_LAYOUT_THEME_SWITCHER && (
          <Menu
            trigger={subMenuTrigger}
            position="left-start"
            offset={2}
            withinPortal
            shadow="md">
            <Menu.Target>
              <Box>
                <Menu.Item
                  leftSection={
                    <IconLayout
                      style={{ width: 16, height: 16 }}
                      stroke={1.5}
                    />
                  }
                  rightSection={
                    <IconChevronRight
                      style={{ width: 14, height: 14 }}
                      stroke={1.5}
                    />
                  }>
                  {t('common:layoutTheme', 'Тема интерфейса')}
                </Menu.Item>
              </Box>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Item
                leftSection={
                  <IconLayoutSidebar
                    style={{ width: 16, height: 16 }}
                    stroke={1.5}
                  />
                }
                onClick={() => handleLayoutThemeChange('classic')}
                className={
                  layoutTheme === 'classic' ? classes.activeItem : undefined
                }>
                {t('common:themeClassic', 'Классическая')}
              </Menu.Item>
              <Menu.Item
                leftSection={
                  <IconLayoutNavbar
                    style={{ width: 16, height: 16 }}
                    stroke={1.5}
                  />
                }
                onClick={() => handleLayoutThemeChange('modern')}
                className={
                  layoutTheme === 'modern' ? classes.activeItem : undefined
                }>
                {t('common:themeModern', 'Современная')}
              </Menu.Item>
            </Menu.Dropdown>
          </Menu>
        )}

        {/* Уведомления - подменю */}
        <Menu
          trigger={subMenuTrigger}
          position="left-start"
          offset={2}
          withinPortal
          shadow="md">
          <Menu.Target>
            <Box>
              <Menu.Item
                leftSection={
                  <IconBell style={{ width: 16, height: 16 }} stroke={1.5} />
                }
                rightSection={
                  <IconChevronRight
                    style={{ width: 14, height: 14 }}
                    stroke={1.5}
                  />
                }>
                {t('common:notifications', 'Уведомления')}
              </Menu.Item>
            </Box>
          </Menu.Target>
          <Menu.Dropdown>
            <Menu.Item
              leftSection={
                notificationPopup ? (
                  <IconBell style={{ width: 16, height: 16 }} stroke={1.5} />
                ) : (
                  <IconBellOff style={{ width: 16, height: 16 }} stroke={1.5} />
                )
              }
              onClick={handleTogglePopup}>
              {t('common:notificationPopup', 'Всплывающие')}
              {notificationPopup ? ' ✓' : ''}
            </Menu.Item>
            <Menu.Item
              leftSection={
                notificationSound ? (
                  <IconVolume style={{ width: 16, height: 16 }} stroke={1.5} />
                ) : (
                  <IconVolumeOff
                    style={{ width: 16, height: 16 }}
                    stroke={1.5}
                  />
                )
              }
              onClick={handleToggleSound}>
              {t('common:notificationSound', 'Звук')}
              {notificationSound ? ' ✓' : ''}
            </Menu.Item>
            {push.isAvailable && (
              <Menu.Item
                leftSection={
                  <IconBellRinging
                    style={{ width: 16, height: 16 }}
                    stroke={1.5}
                  />
                }
                onClick={push.isSubscribed ? push.unsubscribe : push.subscribe}
                disabled={push.isLoading}>
                {t('common:notificationPush', 'Push')}
                {push.isSubscribed ? ' ✓' : ''}
              </Menu.Item>
            )}
          </Menu.Dropdown>
        </Menu>

        {/* Тема и документация: раньше жили иконками в шапке, но нужны редко и
            ни о чём не сигналят — там остались только события. */}
        <Menu.Item
          leftSection={
            isDark ? (
              <IconSun style={{ width: 16, height: 16 }} stroke={1.5} />
            ) : (
              <IconMoon style={{ width: 16, height: 16 }} stroke={1.5} />
            )
          }
          closeMenuOnClick={false}
          onClick={() => setColorScheme(isDark ? 'light' : 'dark')}>
          {isDark
            ? t('common:themeLight', 'Светлая тема')
            : t('common:themeDark', 'Тёмная тема')}
        </Menu.Item>

        <Menu.Item
          leftSection={
            <IconBook style={{ width: 16, height: 16 }} stroke={1.5} />
          }
          onClick={openDocs}>
          {t('common:documentation', 'Документация')}
        </Menu.Item>

        <Menu.Divider />

        {/* Выход */}
        <Menu.Item
          color="red"
          leftSection={
            <IconLogout style={{ width: 16, height: 16 }} stroke={1.5} />
          }
          onClick={handleLogout}>
          {t('common:logout', 'Выход')}
        </Menu.Item>

        {/* Footer — то же что на странице входа */}
        <Box
          ta="center"
          py={6}
          style={{ borderTop: '1px solid var(--mantine-color-gray-3)' }}>
          <Text size="xs" c="dimmed">
            FARA CRM v{publicConfig?.version}
          </Text>
        </Box>
      </Menu.Dropdown>

      <DocsDrawer
        opened={docsOpened}
        onClose={closeDocs}
        initialKey={docKey}
        initialExact={docExact}
      />
    </Menu>
  );
}

export default UserMenu;

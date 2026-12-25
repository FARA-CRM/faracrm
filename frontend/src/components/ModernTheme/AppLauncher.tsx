import { useState } from 'react';
import {
  Box,
  Drawer,
  NavLink,
  Stack,
  Text,
  SimpleGrid,
  UnstyledButton,
  Portal,
} from '@mantine/core';
import { IconApps, IconChartBar, IconMenu2 } from '@tabler/icons-react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { MenuGroup, MenuCategory, MenuSimple } from '@config/menuData';
import classes from './AppLauncher.module.css';

interface AppLauncherProps {
  items: MenuGroup[];
  onSelectGroup: (group: MenuGroup) => void;
  compact?: boolean;
}

export function AppLauncher({
  items,
  onSelectGroup,
  compact = false,
}: AppLauncherProps) {
  const [opened, setOpened] = useState(false);
  const [kiosk, setKiosk] = useState(false);
  const { t } = useTranslation();
  const navigate = useNavigate();

  const dashboardItem: MenuGroup = {
    type: 'group',
    id: 'dashboard',
    label: 'Дашборд',
    labelKey: 'common:dashboard',
    Icon: IconChartBar,
    to: '/dashboard',
  };

  const settingsIdx = items.findIndex(
    item => item.id === 'settings' || item.appKey === 'settings',
  );
  const launcherItems =
    settingsIdx === -1
      ? [...items, dashboardItem]
      : [
          ...items.slice(0, settingsIdx),
          dashboardItem,
          ...items.slice(settingsIdx),
        ];

  // Рекурсивный поиск первого simple элемента
  const findFirstSimple = (
    menuItems: (MenuSimple | MenuCategory)[],
  ): MenuSimple | undefined => {
    for (const item of menuItems) {
      if (item.type === 'simple') {
        return item;
      }
      if (item.type === 'category' && item.submenus?.length) {
        const found = findFirstSimple(item.submenus);
        if (found) return found;
      }
    }
    return undefined;
  };

  const handleGroupClick = (group: MenuGroup) => {
    // Выбираем группу для отображения подменю в хедере
    onSelectGroup(group);

    // Если у группы есть прямой роут, переходим туда
    if (group.to) {
      navigate(group.to);
    } else if (group.submenus && group.submenus.length > 0) {
      // Иначе переходим на первый пункт подменю
      const firstSimple = findFirstSimple(group.submenus);
      if (firstSimple) {
        navigate(firstSimple.to);
      }
    }

    setOpened(false);
  };

  const handleBackdropClick = (e: React.MouseEvent) => {
    // Закрываем только если кликнули на backdrop, а не на контент
    if (e.target === e.currentTarget) {
      setOpened(false);
      setKiosk(false);
    }
  };

  return (
    <>
      {/* Кнопка открытия лаунчера */}
      <UnstyledButton
        className={classes.launcherButton}
        onClick={() => setOpened(true)}
        aria-label={
          compact ? t('common:applications', 'Приложения') : 'Open app launcher'
        }
        aria-expanded={opened}>
        {compact ? <IconMenu2 size={24} /> : <IconApps size={24} />}
      </UnstyledButton>

      {compact && (
        <Drawer
          opened={opened}
          onClose={() => setOpened(false)}
          size="xs"
          title={t('common:applications', 'Приложения')}>
          <Stack gap={4}>
            {launcherItems.map(({ Icon, ...group }) => (
              <NavLink
                key={group.id}
                component="button"
                type="button"
                label={
                  group.labelKey
                    ? t(group.labelKey, { defaultValue: group.label })
                    : group.label
                }
                leftSection={<Icon size={20} />}
                onClick={() => handleGroupClick({ ...group, Icon })}
              />
            ))}
            <NavLink
              component="button"
              type="button"
              label={t('common:kioskMenu', 'Киоск приложений')}
              leftSection={<IconApps size={20} />}
              onClick={() => {
                setOpened(false);
                setKiosk(true);
              }}
            />
          </Stack>
        </Drawer>
      )}
      {((opened && !compact) || kiosk) && (
        <Portal>
          <Box className={classes.overlay} onClick={handleBackdropClick}>
            {/* Та же иконка-кнопка для закрытия — в верхнем левом углу поверх overlay */}
            <UnstyledButton
              className={classes.overlayToggle}
              onClick={() => {
                setOpened(false);
                setKiosk(false);
              }}
              aria-label="Close app launcher">
              <IconApps size={24} />
            </UnstyledButton>

            <Box className={classes.content} onClick={e => e.stopPropagation()}>
              <Text className={classes.title}>
                {t('common:applications', 'Приложения')}
              </Text>
              <SimpleGrid
                cols={{ base: 2, xs: 3, sm: 4, md: 5, lg: 6 }}
                spacing="xl"
                className={classes.grid}>
                {launcherItems.map(group => {
                  const Icon = group.Icon;
                  const displayLabel = group.labelKey
                    ? t(group.labelKey, { defaultValue: group.label })
                    : group.label;

                  return (
                    <UnstyledButton
                      key={group.id}
                      className={classes.appCard}
                      onClick={() => {
                        setKiosk(false);
                        handleGroupClick(group);
                      }}>
                      <Box className={classes.iconWrapper}>
                        <Icon size={56} stroke={1.5} />
                      </Box>
                      <Text className={classes.appLabel}>{displayLabel}</Text>
                    </UnstyledButton>
                  );
                })}
              </SimpleGrid>
            </Box>
          </Box>
        </Portal>
      )}
    </>
  );
}

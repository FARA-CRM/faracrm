import { useState, type ReactNode } from 'react';
import { Box, Text, SimpleGrid, UnstyledButton, Portal } from '@mantine/core';
import { IconApps } from '@tabler/icons-react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { MenuGroup } from '@config/menuData';
import classes from './AppLauncher.module.css';

interface AppLauncherProps {
  items: MenuGroup[];
  trigger?: ReactNode;
  triggerClassName?: string;
  onSelectGroup?: (group: MenuGroup) => void;
}

export function firstGroupPath(group: MenuGroup) {
  return group.to ?? group.submenus?.flatMap(item =>
    item.type === 'simple' ? [item] : item.submenus,
  )[0]?.to;
}

export function AppLauncher({ items, onSelectGroup, trigger, triggerClassName }: AppLauncherProps) {
  const [opened, setOpened] = useState(false);
  const { t } = useTranslation();
  const navigate = useNavigate();

  const handleGroupClick = (group: MenuGroup) => {
    onSelectGroup?.(group);
    const path = firstGroupPath(group);
    if (path) navigate(path);
    setOpened(false);
  };

  const handleBackdropClick = (e: React.MouseEvent) => {
    // Закрываем только если кликнули на backdrop, а не на контент
    if (e.target === e.currentTarget) {
      setOpened(false);
    }
  };

  return (
    <>
      {/* Кнопка открытия лаунчера */}
      <UnstyledButton
        className={triggerClassName ?? classes.launcherButton}
        onClick={() => setOpened(true)}
        aria-label="Open app launcher">
        {trigger ?? <IconApps size={24} />}
      </UnstyledButton>

      {/* Fullscreen overlay с приложениями */}
      {opened && (
        <Portal>
          <Box className={classes.overlay} onClick={handleBackdropClick}>
            {/* Та же иконка-кнопка для закрытия — в верхнем левом углу поверх overlay */}
            <UnstyledButton
              className={classes.overlayToggle}
              onClick={() => setOpened(false)}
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
                {items.map(group => {
                  const Icon = group.Icon;
                  const displayLabel = group.labelKey
                    ? t(group.labelKey, { defaultValue: group.label })
                    : group.label;

                  return (
                    <UnstyledButton
                      key={group.id}
                      className={classes.appCard}
                      onClick={() => handleGroupClick(group)}>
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

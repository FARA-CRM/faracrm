import { ActionIcon, Box, Divider, Flex, Group, NavLink, ScrollArea, Stack, Tooltip } from '@mantine/core';
import { IconChevronLeft, IconChevronRight, IconHome, IconLayoutSidebarFilled } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import type { MenuGroup } from '@config/menuData';
import Logo from '@/components/Logo';
import { AppLauncher, firstGroupPath } from './AppLauncher';
import { FaraPrint } from './FaraPrint';
import classes from './ModernLayout.module.css';

export const brandMark = <span aria-hidden="true">F</span>;

export function DesignSidebar({ items, activeGroup, isHome, expanded, onExpand, onHide }: {
  items: MenuGroup[];
  activeGroup: MenuGroup | null;
  isHome: boolean;
  expanded: boolean;
  onExpand: () => void;
  onHide: () => void;
}) {
  const { t, i18n } = useTranslation();
  const ru = i18n.language.startsWith('ru');
  const expandLabel = expanded
    ? (ru ? 'Свернуть сайдбар' : 'Collapse sidebar')
    : (ru ? 'Развернуть сайдбар' : 'Expand sidebar');
  const hideLabel = ru ? 'Скрыть сайдбар' : 'Hide sidebar';
  const homeLabel = t('common:menu.home', { defaultValue: ru ? 'Главная' : 'Home' });

  return (
    <>
      <FaraPrint count={8} />
      <Group justify="center" h={60} className={classes.sidebarBrandRow}>
        <AppLauncher items={items} trigger={expanded ? <Logo /> : brandMark}
          triggerClassName={expanded ? classes.brandWordmark : classes.brandMark} />
      </Group>
      <ScrollArea p="xs" style={{ flex: 1, minHeight: 0 }}>
        <Stack component="nav" gap={4} aria-label={ru ? 'Приложения' : 'Applications'}
          className={expanded ? undefined : classes.sidebarIcons}>
          <Tooltip label={homeLabel} position="right" disabled={expanded}>
            <NavLink component={Link} to="/dashboard" aria-label={homeLabel}
              aria-current={isHome ? 'page' : undefined} variant="filled" mih={40}
              style={{ borderRadius: 'var(--mantine-radius-md)' }}
              label={expanded ? homeLabel : undefined} leftSection={<IconHome size={20} />} active={isHome} />
          </Tooltip>
          {items.map(group => {
            const to = firstGroupPath(group);
            if (!to) return null;
            const label = group.labelKey ? t(group.labelKey, { defaultValue: group.label }) : group.label;
            const selected = activeGroup?.id === group.id;
            return (
              <Tooltip key={group.id} label={label} position="right" disabled={expanded}>
                <NavLink component={Link} to={to} aria-label={label}
                  aria-current={selected ? 'true' : undefined} variant="filled" mih={40}
                  style={{ borderRadius: 'var(--mantine-radius-md)' }}
                  label={expanded ? label : undefined} leftSection={<group.Icon size={20} />} active={selected} />
              </Tooltip>
            );
          })}
        </Stack>
      </ScrollArea>
      <Box component="footer">
        <Divider />
        <Flex p="xs" gap="xs" align="center" justify="center" direction={expanded ? 'row' : 'column'}>
          <Tooltip label={expandLabel} position={expanded ? 'top' : 'right'}>
            <ActionIcon size="lg" variant="default" aria-label={expandLabel}
              aria-expanded={expanded} onClick={onExpand}>
              {expanded ? <IconChevronLeft size={18} /> : <IconChevronRight size={18} />}
            </ActionIcon>
          </Tooltip>
          <Tooltip label={hideLabel} position={expanded ? 'top' : 'right'}>
            <ActionIcon size="lg" variant="default" aria-label={hideLabel} onClick={onHide}>
              <IconLayoutSidebarFilled size={19} />
            </ActionIcon>
          </Tooltip>
        </Flex>
      </Box>
    </>
  );
}

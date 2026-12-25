import { useMemo, useState } from 'react';
import {
  ActionIcon,
  Box,
  Button,
  Divider,
  Flex,
  Menu,
  NavLink,
  ScrollArea,
  Stack,
  Tooltip,
  Group,
} from '@mantine/core';
import { Link } from 'react-router-dom';
import {
  IconCheck,
  IconChevronLeft,
  IconLayoutSidebar,
} from '@tabler/icons-react';
import { useDispatch, useSelector } from 'react-redux';
import { useTranslation } from 'react-i18next';
import type { MenuGroup } from '@config/menuData';
import { selectCurrentSession, storeSession } from '@/slices/authSlice';
import { useUpdateMutation } from '@/services/api/crudApi';
import classes from './ModernLayout.module.css';

export type SidebarMode = 'off' | 'wide' | 'icons' | 'hidden';

export interface AppLinkItem {
  group: MenuGroup;
  links: string[];
  to?: string;
}

export function useSidebarPreferences(usesAppDrawer: boolean) {
  const dispatch = useDispatch();
  const session = useSelector(selectCurrentSession);
  const uid = session?.user_id?.id;

  const [updateUser] = useUpdateMutation();

  const allPrefs = useMemo(() => {
    const src = session?.user_id?.ui_preferences;
    return src && typeof src === 'object' && !Array.isArray(src)
      ? (src as Record<string, any>)
      : {};
  }, [session?.user_id?.ui_preferences]);

  const sidebar: SidebarMode = allPrefs.sidebar?.mode ?? 'off';
  const [dragWidth, setDragWidth] = useState<number | null>(null);
  const [resizing, setResizing] = useState(false);

  const savedWidth = Number(allPrefs.sidebar?.width) || 200;
  const width = dragWidth ?? savedWidth;

  const saveSidebarPrefs = async (
    nextMode: SidebarMode,
    nextWidth = savedWidth,
  ) => {
    if (!uid) return;
    const nextPrefs = {
      ...allPrefs,
      sidebar: {
        ...(allPrefs.sidebar && typeof allPrefs.sidebar === 'object'
          ? allPrefs.sidebar
          : {}),
        mode: nextMode,
        width: nextWidth,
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

  const showSidebar =
    !usesAppDrawer && (sidebar === 'wide' || sidebar === 'icons');
  const sidebarWidth = !showSidebar ? 0 : sidebar === 'icons' ? 58 : width;

  return {
    sidebar,
    sidebarWidth,
    width,
    resizing,
    setResizing,
    setDragWidth,
    saveSidebarPrefs,
  };
}

interface AppSidebarProps {
  sidebar: SidebarMode;
  width: number;
  appLinks: AppLinkItem[];
  activeGroup: MenuGroup | null;
  onSavePrefs: (mode: SidebarMode, width?: number) => void;
  onResizingChange: (resizing: boolean) => void;
  onDragWidthChange: (width: number | null) => void;
}

export function AppSidebar({
  sidebar,
  width,
  appLinks,
  activeGroup,
  onSavePrefs,
  onResizingChange,
  onDragWidthChange,
}: AppSidebarProps) {
  const { t, i18n } = useTranslation('workspace');
  const ru = i18n.language.startsWith('ru');
  const sidebarLabel = ru ? 'Боковое меню' : 'Sidebar';
  const isIcons = sidebar === 'icons';
  const panelWidth = isIcons ? 58 : width;

  const resize = (value: number) => Math.min(320, Math.max(160, value));

  return (
    <Flex
      direction="column"
      pos="relative"
      w={panelWidth}
      className={classes.sidebarPanel}
      style={{ flexShrink: 0, minHeight: 0 }}>
      <ScrollArea p="xs" style={{ flex: 1, minHeight: 0 }}>
        <Stack component="nav" gap={4} aria-label={sidebarLabel}>
          {appLinks.map(({ group, to }) => {
            if (!to) return null;
            const label = group.labelKey
              ? t(group.labelKey, { defaultValue: group.label })
              : group.label;
            return (
              <Tooltip
                key={group.id}
                label={label}
                position="right"
                disabled={!isIcons}>
                <NavLink
                  component={Link}
                  to={to}
                  aria-label={label}
                  variant="light"
                  data-icons={isIcons || undefined}
                  className={classes.sidebarLink}
                  label={isIcons ? undefined : label}
                  leftSection={<group.Icon size={20} />}
                  active={activeGroup?.id === group.id}
                />
              </Tooltip>
            );
          })}
        </Stack>
      </ScrollArea>

      <Box component="footer">
        <Divider />
        <Group
          p="xs"
          gap="xs"
          wrap="nowrap"
          justify={isIcons ? 'center' : 'space-between'}>
          <Menu position="top-start" floatingStrategy="fixed" withinPortal>
            <Menu.Target>
              {isIcons ? (
                <ActionIcon
                  variant="default"
                  size="md"
                  aria-label={sidebarLabel}>
                  <IconLayoutSidebar size={18} />
                </ActionIcon>
              ) : (
                <Button
                  variant="default"
                  size="xs"
                  leftSection={<IconLayoutSidebar size={16} />}>
                  {sidebarLabel}
                </Button>
              )}
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Item
                leftSection={
                  sidebar === 'wide' ? <IconCheck size={16} /> : undefined
                }
                onClick={() => onSavePrefs('wide')}>
                {ru ? 'Показать полностью' : 'Expand'}
              </Menu.Item>
              <Menu.Item
                leftSection={
                  sidebar === 'icons' ? <IconCheck size={16} /> : undefined
                }
                onClick={() => onSavePrefs('icons')}>
                {ru ? 'Только иконки' : 'Icons only'}
              </Menu.Item>
              <Menu.Item onClick={() => onSavePrefs('hidden')}>
                {ru ? 'Скрыть' : 'Hide'}
              </Menu.Item>
              <Menu.Item onClick={() => onSavePrefs('off')}>
                {ru ? 'Выключить' : 'Turn off'}
              </Menu.Item>
            </Menu.Dropdown>
          </Menu>
          {sidebar === 'wide' && (
            <Tooltip label={ru ? 'Свернуть до иконок' : 'Collapse to icons'}>
              <ActionIcon
                variant="default"
                size="md"
                aria-label={ru ? 'Свернуть до иконок' : 'Collapse to icons'}
                onClick={() => onSavePrefs('icons')}>
                <IconChevronLeft size={18} />
              </ActionIcon>
            </Tooltip>
          )}
        </Group>
      </Box>

      {sidebar === 'wide' && (
        <div
          className={classes.resizeHandle}
          role="separator"
          tabIndex={0}
          aria-label={ru ? 'Ширина бокового меню' : 'Sidebar width'}
          aria-orientation="vertical"
          aria-valuemin={160}
          aria-valuemax={320}
          aria-valuenow={width}
          onPointerDown={event => {
            event.currentTarget.setPointerCapture(event.pointerId);
            onResizingChange(true);
          }}
          onPointerMove={event => {
            if (event.currentTarget.hasPointerCapture(event.pointerId)) {
              const next = resize(
                event.clientX -
                  (event.currentTarget.parentElement?.getBoundingClientRect()
                    .left ?? 0),
              );
              onDragWidthChange(next);
            }
          }}
          onLostPointerCapture={() => {
            onResizingChange(false);
            onSavePrefs('wide', width);
            onDragWidthChange(null);
          }}
          onKeyDown={event => {
            if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
              event.preventDefault();
              const next = resize(
                width + (event.key === 'ArrowLeft' ? -10 : 10),
              );
              onSavePrefs('wide', next);
            }
          }}
        />
      )}
    </Flex>
  );
}

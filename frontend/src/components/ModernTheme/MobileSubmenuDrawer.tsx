import { useState, type ReactNode } from 'react';
import {
  Drawer,
  Button,
  Group,
  Menu,
  UnstyledButton,
  Text,
  Stack,
  Box,
} from '@mantine/core';
import { IconCheck, IconChevronDown } from '@tabler/icons-react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  MenuGroup,
  MenuCategory,
  MenuSimple,
  isMenuCategory,
} from '@config/menuData';
import { WorkspacePageTags } from './WorkspacePageTags';
import classes from './MobileSubmenuDrawer.module.css';

interface MobileSubmenuDrawerProps {
  activeGroup: MenuGroup | null;
}

/**
 * Кнопка + Drawer для подменю активной группы на мобиле.
 * На десктопе подменю показывает HorizontalMenu, на мобиле этот компонент.
 */
export function MobileSubmenuDrawer({ activeGroup }: MobileSubmenuDrawerProps) {
  const [opened, setOpened] = useState(false);
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();

  // Если активной группы нет или у неё нет подменю — кнопку не показываем.
  if (!activeGroup || !activeGroup.submenus?.length) {
    return null;
  }

  const handlePick = (item: MenuSimple) => {
    navigate(item.to);
    setOpened(false);
  };

  const groupLabel = activeGroup.labelKey
    ? t(activeGroup.labelKey, { defaultValue: activeGroup.label })
    : activeGroup.label;

  const currentPath = location.pathname + location.search;

  return (
    <>
      <UnstyledButton
        className={classes.button}
        onClick={() => setOpened(true)}
        aria-label="Open submenu">
        <IconChevronDown size={22} />
      </UnstyledButton>

      <Drawer
        opened={opened}
        onClose={() => setOpened(false)}
        position="right"
        size="80%"
        title={groupLabel}
        padding="md"
        classNames={{ title: classes.drawerTitle }}>
        <Stack gap="xs">
          {activeGroup.submenus.map(item =>
            isMenuCategory(item) ? (
              <CategoryBlock
                key={item.id}
                category={item}
                onPick={handlePick}
                t={t}
                currentPath={currentPath}
              />
            ) : (
              <SubmenuRow
                key={item.id}
                item={item}
                onPick={handlePick}
                t={t}
                isActive={currentPath === item.to}
              />
            ),
          )}
        </Stack>
      </Drawer>
    </>
  );
}

// ── Подкомпоненты ─────────────────────────────────────────────────

interface SubmenuRowProps {
  item: MenuSimple;
  onPick: (item: MenuSimple) => void;
  t: (key: string, options?: { defaultValue: string }) => string;
  isActive: boolean;
}

function SubmenuRow({ item, onPick, t, isActive }: SubmenuRowProps) {
  const label = item.labelKey
    ? t(item.labelKey, { defaultValue: item.label })
    : item.label;
  return (
    <UnstyledButton
      className={classes.row}
      data-active={isActive || undefined}
      onClick={() => onPick(item)}>
      <Text size="md" fw={500}>
        {label}
      </Text>
    </UnstyledButton>
  );
}

interface CategoryBlockProps {
  category: MenuCategory;
  onPick: (item: MenuSimple) => void;
  t: (key: string, options?: { defaultValue: string }) => string;
  currentPath: string;
}

function CategoryBlock({
  category,
  onPick,
  t,
  currentPath,
}: CategoryBlockProps) {
  const label = category.labelKey
    ? t(category.labelKey, { defaultValue: category.label })
    : category.label;
  return (
    <Box className={classes.categoryBlock}>
      <Text className={classes.categoryHeader}>{label}</Text>
      <Stack gap={4}>
        {category.submenus.map(sub => (
          <SubmenuRow
            key={sub.id}
            item={sub}
            onPick={onPick}
            t={t}
            isActive={currentPath === sub.to}
          />
        ))}
      </Stack>
    </Box>
  );
}

export function WorkspaceSectionMenu({ activeGroup, mobile, compact, search }: {
  activeGroup: MenuGroup | null;
  mobile: boolean;
  compact: boolean;
  search: ReactNode;
}) {
  const [opened, setOpened] = useState(false);
  const { t, i18n } = useTranslation();
  const location = useLocation();

  const items = activeGroup?.submenus;
  if (!activeGroup || !items?.length) return <>{search}</>;

  const ru = i18n.language.startsWith('ru');
  const label = ru ? 'Разделы' : 'Sections';
  const moreLabel = ru ? 'Ещё' : 'More';
  const displayLabel = (item: { label: string; labelKey?: string }) =>
    item.labelKey ? t(item.labelKey, { defaultValue: item.label }) : item.label;

  const categories = items.filter(isMenuCategory).filter(item => item.submenus.length);
  const directPages = items.filter((item): item is MenuSimple => !isMenuCategory(item));
  const sections = [
    ...(directPages.length ? [{
      id: 'main', label: t('common:navigationMain', 'Основное'), pages: directPages,
    }] : []),
    ...categories.map(category => ({
      id: category.id, label: displayLabel(category), pages: category.submenus,
    })),
  ];
  const allPages = sections.flatMap(section => section.pages);
  const activePage = allPages.find(item => item.to === location.pathname + location.search)
    ?? allPages.find(item => !item.to.includes('?') &&
      (location.pathname === item.to || location.pathname.startsWith(item.to + '/')));
  const activeSection = sections.find(section => section.pages.some(page => page.id === activePage?.id))
    ?? sections[0];

  const compactTitle = activePage ? displayLabel(activePage) : displayLabel(activeGroup);
  const compactLabel = `${moreLabel}: ${compactTitle}`;

  const entry = (item: MenuSimple) => {
    const selected = activePage?.id === item.id;
    const link = { to: item.to, 'aria-current': selected ? 'page' as const : undefined };
    return mobile ? (
      <UnstyledButton key={item.id} component={Link} {...link}
        className={classes.compactLink} data-selected={selected || undefined}
        onClick={() => setOpened(false)}>
        {displayLabel(item)}
        {selected && <IconCheck size={15} aria-hidden="true" />}
      </UnstyledButton>
    ) : (
      <Menu.Item key={item.id} component={Link} {...link}
        className={classes.compactLink} data-selected={selected || undefined}
        rightSection={selected && <IconCheck size={15} aria-hidden="true" />}>
        {displayLabel(item)}
      </Menu.Item>
    );
  };

  const entries = (
    <div className={classes.menuColumns}>
      <Stack gap={3} className={classes.menuColumn}>
        {sections.map(section => (
          <Stack key={section.id} gap={3}>
            {categories.length > 0 && (mobile
              ? <Text className={classes.compactLabel}>{section.label}</Text>
              : <Menu.Label className={classes.compactLabel}>{section.label}</Menu.Label>)}
            {section.pages.map(entry)}
          </Stack>
        ))}
      </Stack>
    </div>
  );

  if (mobile) {
    return (
      <>
        <div className={classes.topSearch}>{search}</div>
        <Button size="compact-sm" variant="light" radius="xl"
          aria-label={compactLabel} aria-expanded={opened} title={compactTitle}
          data-opened={opened || undefined} className={classes.compactCurrent}
          rightSection={<IconChevronDown size={13} aria-hidden="true" />}
          onClick={() => setOpened(true)}>
          {compactTitle}
        </Button>
        <Drawer opened={opened} onClose={() => setOpened(false)} position="bottom"
          title={displayLabel(activeGroup)} size="min(70dvh, 36rem)" radius="md"
          classNames={{ body: classes.sheetBody, title: classes.drawerTitle }}>
          <nav aria-label={label}>{entries}</nav>
        </Drawer>
      </>
    );
  }

  if (compact) {
    return (
      <>
        <div className={classes.topSearch}>{search}</div>
        <Menu opened={opened} onChange={setOpened} position="bottom-start" offset={8}
          width={250} radius="md" shadow="md" classNames={{ dropdown: classes.compactMenu }}>
          <Menu.Target>
            <Button size="compact-sm" variant="light" radius="xl"
              aria-label={compactLabel} title={compactTitle}
              data-opened={opened || undefined} className={classes.compactCurrent}
              rightSection={<IconChevronDown size={13} aria-hidden="true" />}>
              {compactTitle}
            </Button>
          </Menu.Target>
          <Menu.Dropdown>{entries}</Menu.Dropdown>
        </Menu>
      </>
    );
  }

  const pages = activeSection?.pages ?? [];
  return (
    <div className={classes.topNavigation}>
      <div className={classes.topSearch}>{search}</div>

      {categories.length > 0 && (
        <Group component="nav" aria-label={ru ? 'Модули' : 'Modules'} gap={4} wrap="nowrap" className={classes.moduleTags}>
          {sections.map(section => {
            const selected = activeSection.id === section.id;
            return (
              <Button key={section.id} component={Link} to={section.pages[0].to}
                size="compact-sm" radius="xl" variant={selected ? 'filled' : 'default'}
                aria-current={selected ? 'true' : undefined} className={classes.navigationTag}>
                {section.label}
              </Button>
            );
          })}
        </Group>
      )}

      {categories.length > 0 && pages.length > 0 && (
        <span className={classes.levelDivider} aria-hidden="true" />
      )}

      {pages.length > 0 && (
        <WorkspacePageTags
          pages={pages.map(item => ({ ...item, label: displayLabel(item) }))}
          activeId={activePage?.id}
          label={ru ? 'Страницы раздела' : 'Section pages'}
          moreLabel={moreLabel}
        />
      )}
    </div>
  );
}

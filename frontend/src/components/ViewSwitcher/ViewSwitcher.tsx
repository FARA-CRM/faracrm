import { ActionIcon, Group, Menu, Tooltip } from '@mantine/core';
import { IconList, IconLayoutKanban, IconFileText, IconTimeline, IconChevronDown, IconCheck } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import classes from './ViewSwitcher.module.css';

export type ViewType = 'list' | 'kanban' | 'gantt' | 'form';

interface ViewSwitcherProps {
  value: ViewType;
  onChange: (value: ViewType) => void;
  availableViews?: ViewType[];
  compactOnNarrow?: boolean;
}

const viewIcons = {
  list: IconList,
  kanban: IconLayoutKanban,
  gantt: IconTimeline,
  form: IconFileText,
};

export function ViewSwitcher({
  value,
  onChange,
  availableViews = ['list', 'form'],
  compactOnNarrow = false,
}: ViewSwitcherProps) {
  const { t } = useTranslation('common');

  const views = [
    { id: 'list' as const, label: t('viewSwitcher.list', 'Список') },
    { id: 'kanban' as const, label: t('viewSwitcher.kanban', 'Канбан') },
    { id: 'gantt' as const, label: t('viewSwitcher.gantt', 'Гант') },
    { id: 'form' as const, label: t('viewSwitcher.form', 'Форма') },
  ].filter(view => availableViews.includes(view.id));

  const selectedView = views.find(view => view.id === value);
  const SelectedIcon = selectedView ? viewIcons[selectedView.id] : IconList;
  return (
    <>
      {compactOnNarrow && (
        <Menu shadow="md" radius="md" position="bottom-end">
          <Menu.Target>
            <ActionIcon variant="default" size="lg" className={classes.compact}
              aria-label={t('viewSwitcher.choose', 'Вид')}>
              <SelectedIcon size={16} aria-hidden="true" />
              <IconChevronDown size={10} aria-hidden="true" />
            </ActionIcon>
          </Menu.Target>
          <Menu.Dropdown>
            {views.map(view => {
              const Icon = viewIcons[view.id];
              return (
                <Menu.Item key={view.id} leftSection={<Icon size={16} aria-hidden="true" />}
                  rightSection={value === view.id && <IconCheck size={14} aria-hidden="true" />}
                  onClick={() => onChange(view.id)}>
                  {view.label}
                </Menu.Item>
              );
            })}
          </Menu.Dropdown>
        </Menu>
      )}
      <Group gap={4} className={compactOnNarrow ? classes.expanded : undefined}>
        {views.map(view => {
          const Icon = viewIcons[view.id];
          const isActive = value === view.id;

          return (
            <Tooltip key={view.id} label={view.label} position="bottom" withArrow>
              <ActionIcon
                variant={isActive ? 'filled' : 'subtle'}
                color={isActive ? 'blue' : 'gray'}
                size="md"
                aria-label={view.label}
                aria-pressed={isActive}
                onClick={() => onChange(view.id)}
              >
                <Icon size={18} />
              </ActionIcon>
            </Tooltip>
          );
        })}
      </Group>
    </>
  );
}

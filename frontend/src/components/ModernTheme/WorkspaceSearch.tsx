import { workspacePath } from '@/fara_workspace/paths';
import { useState } from 'react';
import { ActionIcon, Button, Modal, Stack, Text, TextInput, Tooltip } from '@mantine/core';
import { useDisclosure, useHotkeys } from '@mantine/hooks';
import { IconSearch } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import type { MenuGroup } from '@/config/menuData';
import classes from './ModernLayout.module.css';

export function WorkspaceSearch({ groups }: { groups: MenuGroup[] }) {
  const { t, i18n } = useTranslation();
  const ru = i18n.language.startsWith('ru');
  const label = ru ? 'Поиск по разделам CRM' : 'Search CRM sections';
  const [opened, { open, close }] = useDisclosure(false);
  const [query, setQuery] = useState('');
  const workspace = { label: ru ? 'Рабочая область' : 'Workspace', to: workspacePath };
  const links = [workspace, ...groups.flatMap(group => [
    ...(group.to ? [{ ...group, to: group.to }] : []),
    ...(group.submenus ?? []).flatMap(item => item.type === 'category' ? item.submenus : [item]),
  ].map(item => ({ label: item.labelKey ? t(item.labelKey, { defaultValue: item.label }) : item.label, to: item.to })))];
  const options = [...new Map(links.map(item => [item.to, item])).values()]
    .filter(item => item.label.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()))
    .slice(0, 10);

  function show() {
    setQuery('');
    open();
  }

  useHotkeys([['mod+k', show]]);

  return <>
    <Tooltip label={`${label} · Ctrl+K`}>
      <ActionIcon className={classes.workspaceSearch} size="lg" radius="md" variant="default"
        aria-label={label} aria-keyshortcuts="Control+k Meta+k" onClick={show}>
        <IconSearch size={17} aria-hidden="true" />
      </ActionIcon>
    </Tooltip>
    <Modal opened={opened} onClose={close} title={label}>
      <Stack gap="xs">
        <TextInput data-autofocus aria-label={label} leftSection={<IconSearch size={16} />} value={query}
          onChange={event => setQuery(event.currentTarget.value)} />
        {options.map(item => (
          <Button key={item.to} variant="default" component={Link} to={item.to} onClick={close}>
            {item.label}
          </Button>
        ))}
        {!options.length && <Text size="sm">{ru ? 'Разделы не найдены' : 'No sections found'}</Text>}
      </Stack>
    </Modal>
  </>;
}

import { Menu } from '@mantine/core';
import { IconChevronDown, IconX } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { useSearchQuery } from '@/services/api/crudApi';
import { useChatFilter } from '../hooks/useChatFilter';
import { connectorIcon } from './connectorMeta';
import chipClasses from './ChatFilterChips.module.css';

interface Connector {
  id: number;
  type: string;
  name: string;
  category?: string | null;
}

/**
 * Чип «Источник ▾» у клиентов: коннекторы — пунктами меню, поэтому ширина
 * не растёт с их числом.
 */
export function ConnectorFilter() {
  const { t } = useTranslation('chat');
  const { filter, update } = useChatFilter();
  const { data } = useSearchQuery({
    model: 'chat_connector',
    fields: ['id', 'type', 'name', 'category'],
    filter: [['active', '=', true]],
    limit: 200,
  });
  // Уведомления (web_push) — не канал переписки.
  const connectors = ((data?.data as unknown as Connector[]) || []).filter(
    c => c.category !== 'notification',
  );
  if (!connectors.length && !filter.connector_id) return null;

  const current = connectors.find(c => c.id === filter.connector_id);
  return (
    <Menu position="bottom-start" withinPortal shadow="md">
      <Menu.Target>
        <button
          type="button"
          className={chipClasses.chip}
          data-active={!!filter.connector_id || undefined}>
          {current && connectorIcon(current.type, 14)}
          {current?.name ?? t('source', 'Источник')}
          <IconChevronDown size={12} />
        </button>
      </Menu.Target>
      <Menu.Dropdown>
        {filter.connector_id && (
          <Menu.Item
            leftSection={<IconX size={14} />}
            onClick={() => update({ connector_id: undefined })}>
            {t('allSources', 'Все источники')}
          </Menu.Item>
        )}
        {connectors.map(c => (
          <Menu.Item
            key={c.id}
            leftSection={connectorIcon(c.type, 14)}
            onClick={() => update({ connector_id: c.id })}>
            {c.name}
          </Menu.Item>
        ))}
      </Menu.Dropdown>
    </Menu>
  );
}

export default ConnectorFilter;

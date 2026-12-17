import { Group, ThemeIcon, Tooltip } from '@mantine/core';
import type { ChatConnector } from '@/services/api/chat';
import { connectorColors, connectorIcon } from './connectorMeta';

export function ChatChannelLabels({ connectors }: { connectors?: ChatConnector[] }) {
  if (!connectors?.length) return null;

  return (
    <Group gap={3} wrap="nowrap" style={{ flexShrink: 0 }}>
      {connectors.map(({ id, type, name }) => (
        <Tooltip key={id} label={name}>
          <ThemeIcon size={18} variant="light" color={connectorColors[type] ?? 'gray'}
            role="img" aria-label={name}>
            {connectorIcon(type, 12)}
          </ThemeIcon>
        </Tooltip>
      ))}
    </Group>
  );
}

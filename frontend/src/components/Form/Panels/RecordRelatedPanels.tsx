import { useEffect, useRef } from 'react';
import { useMediaQuery } from '@mantine/hooks';
import { Box, CloseButton, Group, Paper, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { RecordPanelContent, recordPanelTitle, type PanelType } from './FormPanels';
import classes from '../RecordForm.module.css';

type Panel = NonNullable<PanelType>;

export function RecordRelatedPanels({ model, id, opened, visited, onClose }: {
  model: string;
  id: number;
  opened: Panel[];
  visited: Panel[];
  onClose: (panel: Panel) => void;
}) {
  const { t } = useTranslation(['activity', 'common']);
  const stacked = useMediaQuery('(max-width: 1199px)');
  const container = useRef<HTMLElement>(null);
  const previous = useRef<Panel[]>([]);
  useEffect(() => {
    const added = opened.find(panel => !previous.current.includes(panel));
    previous.current = opened;
    if (stacked && added) {
      container.current?.querySelector(`[data-record-panel="${added}"]`)?.scrollIntoView({ block: 'nearest' });
    }
  }, [opened, stacked]);

  if (!visited.length) return null;

  return (
    <aside ref={container} className={classes.related} hidden={!opened.length} aria-label={t('common:recordRelatedPanels')}>
      {visited.map(panel => {
        const title = recordPanelTitle(t, panel);
        const selfScroll = panel === 'feed' || panel === 'messages';
        return (
          <Paper key={panel} component="section" data-record-panel={panel} aria-label={title} hidden={!opened.includes(panel)}
            withBorder radius="md" className={classes.relatedCard}>
            <Group justify="space-between" px="sm" py={6} className={classes.panelHeading}>
              <Text fw={600} size="sm">{title}</Text>
              <CloseButton size="sm" onClick={() => onClose(panel)} aria-label={t('common:hideRecordPanel', { panel: title })} />
            </Group>
            <Box className={selfScroll ? classes.conversation : undefined} p={selfScroll ? 0 : 'sm'}>
              <RecordPanelContent resModel={model} resId={id} panel={panel} />
            </Box>
          </Paper>
        );
      })}
    </aside>
  );
}

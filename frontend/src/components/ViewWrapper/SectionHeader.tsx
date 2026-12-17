import type { ReactNode } from 'react';
import { Box, Group, Paper, Title } from '@mantine/core';
import classes from './SectionHeader.module.css';

interface SectionHeaderProps {
  title: ReactNode;
  search?: ReactNode;
  viewSwitcher?: ReactNode;
  actions?: ReactNode;
}

export function SectionHeader({ title, search, viewSwitcher, actions }: SectionHeaderProps) {
  return (
    <Paper component="header" withBorder radius="md" className={classes.frame}>
      <div className={classes.row}>
        <Title order={1} size="h3" className={classes.title}>{title}</Title>
        {search && <Box className={classes.search}>{search}</Box>}
        {(viewSwitcher || actions) && (
          <Group className={classes.controls} gap="xs">
            {viewSwitcher && <Box className={classes.views}>{viewSwitcher}</Box>}
            {actions && <Group className={classes.actions} gap="xs">{actions}</Group>}
          </Group>
        )}
      </div>
    </Paper>
  );
}

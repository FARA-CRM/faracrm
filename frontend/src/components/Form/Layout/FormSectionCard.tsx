import { Box, Paper, Text } from '@mantine/core';
import { IconChevronDown } from '@tabler/icons-react';
import { useState, type ReactNode } from 'react';
import classes from './FormLayout.module.css';

export function FormSectionCard({ title, icon, badge, defaultOpened = true, children }: {
  title: string;
  icon?: ReactNode;
  badge?: ReactNode;
  defaultOpened?: boolean;
  children: ReactNode;
}) {
  const [opened, setOpened] = useState(defaultOpened);

  return (
    <Paper component="details" withBorder radius="md" open={opened} className={classes.recordSection}>
      <summary className={classes.recordSummary} onClick={event => {
        event.preventDefault();
        setOpened(current => !current);
      }}>
        {icon}
        <Text component="span" fw={600}>{title}</Text>
        {badge}
        <IconChevronDown className={classes.recordChevron} size={16} aria-hidden="true" />
      </summary>
      <Box p="sm">{children}</Box>
    </Paper>
  );
}

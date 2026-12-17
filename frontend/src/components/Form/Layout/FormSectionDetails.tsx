import { useContext, useEffect, useState, type ReactNode } from 'react';
import { Box, Paper } from '@mantine/core';
import { IconChevronDown } from '@tabler/icons-react';
import { FormSectionPreferencesContext } from '../FormContext';
import classes from './FormLayout.module.css';

export function FormSectionDetails({ title, icon, preferenceKey, defaultOpened, sectionMargin, withBorder = true, padding = 'sm', children }: {
  title: string;
  icon?: ReactNode;
  preferenceKey?: string;
  defaultOpened: boolean;
  sectionMargin?: boolean;
  withBorder?: boolean;
  padding?: 'sm' | 0;
  children: ReactNode;
}) {
  const preferences = useContext(FormSectionPreferencesContext);
  const controlled = preferences && preferenceKey;
  const [localOpen, setLocalOpen] = useState(defaultOpened);
  const open = controlled ? preferences.isOpen(preferenceKey, defaultOpened) : localOpen;

  const [visited, setVisited] = useState(open);
  useEffect(() => {
    if (open && !visited) setVisited(true);
  }, [open, visited]);

  return (
    <Paper component="details" withBorder={withBorder} radius="md" open={open}
      className={sectionMargin ? `${classes.sectionPaper} ${classes.sectionTab}` : classes.sectionTab}>
      <summary className={classes.sectionTabSummary} onClick={event => {
        event.preventDefault();
        if (controlled) preferences.setOpen(preferenceKey, !open);
        else setLocalOpen(current => !current);
      }}>
        {icon}
        <span>{title}</span>
        <IconChevronDown size={16} className={classes.sectionTabChevron} aria-hidden="true" />
      </summary>
      <Box p={padding} className={classes.sectionTabBody}>{(open || visited) && children}</Box>
    </Paper>
  );
}

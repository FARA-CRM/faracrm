import { useLayoutEffect, useRef, useState } from 'react';
import { Button, Menu } from '@mantine/core';
import { IconChevronDown } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import classes from './MobileSubmenuDrawer.module.css';

interface PageTag {
  id: string;
  to: string;
  label: string;
}

export function WorkspacePageTags({ pages, activeId, label, moreLabel }: {
  pages: PageTag[];
  activeId?: string;
  label: string;
  moreLabel: string;
}) {
  const listRef = useRef<HTMLElement>(null);
  const measureRef = useRef<HTMLDivElement>(null);
  const [visibleIds, setVisibleIds] = useState<string[]>();
  const layoutKey = JSON.stringify([pages, activeId, moreLabel]);

  useLayoutEffect(() => {
    const list = listRef.current;
    const measure = measureRef.current;
    if (!list || !measure) return;

    const fit = () => {
      const probes = Array.from(measure.children) as HTMLElement[];
      const widths = probes.map(tag => tag.getBoundingClientRect().width);
      const gap = Number.parseFloat(getComputedStyle(measure).columnGap) || 0;
      const moreWidth = widths.pop() ?? 0;
      const available = list.clientWidth;
      const fullWidth = widths.reduce((total, width) => total + width, 0) +
        Math.max(0, widths.length - 1) * gap;
      const ids = probes.slice(0, -1).map(probe => probe.dataset.pageId!);

      let next = ids;
      if (fullWidth > available) {
        const activeIndex = ids.findIndex(id => id === activeId);
        const shown = new Set<number>();
        let remaining = available - moreWidth;
        if (activeIndex >= 0) {
          shown.add(activeIndex);
          remaining -= widths[activeIndex] + gap;
        }
        for (const [index, width] of widths.entries()) {
          if (index === activeIndex) continue;
          if (width + gap > remaining) break;
          shown.add(index);
          remaining -= width + gap;
        }
        next = ids.filter((_, index) => shown.has(index));
      }
      setVisibleIds(current => current?.length === next.length &&
        current.every((id, index) => id === next[index]) ? current : next);
    };

    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(list);
    observer.observe(measure);
    return () => observer.disconnect();
  }, [layoutKey, activeId]);

  const shown = new Set(visibleIds ?? []);
  // При смене маршрута активный тег отображается сразу, до нового замера.
  if (activeId) shown.add(activeId);
  const hidden = pages.filter(item => !shown.has(item.id));
  const options = { size: 'compact-sm', radius: 'xl', className: classes.navigationTag } as const;

  return (
    <nav ref={listRef} aria-label={label} className={classes.pageTags}>
      <div ref={measureRef} className={classes.tagMeasure} aria-hidden="true">
        {pages.map(item => (
          <Button key={item.id} component="span" data-page-id={item.id} {...options}
            variant={activeId === item.id ? 'light' : 'default'}>
            {item.label}
          </Button>
        ))}
        <Button component="span" {...options} variant="default" rightSection={<IconChevronDown size={13} />}>
          {moreLabel}
        </Button>
      </div>
      {pages.filter(item => shown.has(item.id)).map(item => (
        <Button key={item.id} component={Link} to={item.to} {...options}
          data-active-page={activeId === item.id || undefined}
          variant={activeId === item.id ? 'light' : 'default'}
          aria-current={activeId === item.id ? 'page' : undefined} title={item.label}>
          {item.label}
        </Button>
      ))}
      {hidden.length > 0 && (
        <Menu withinPortal position="bottom-end" offset={8} width={250}
          radius="md" shadow="md" classNames={{ dropdown: classes.compactMenu }}>
          <Menu.Target>
            <Button {...options} variant="default" rightSection={<IconChevronDown size={13} aria-hidden="true" />}>
              {moreLabel}
            </Button>
          </Menu.Target>
          <Menu.Dropdown className={classes.overflowMenu}>
            {hidden.map(item => (
              <Menu.Item key={item.id} component={Link} to={item.to} className={classes.compactLink}>
                {item.label}
              </Menu.Item>
            ))}
          </Menu.Dropdown>
        </Menu>
      )}
    </nav>
  );
}

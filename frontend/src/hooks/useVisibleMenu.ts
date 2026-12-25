import { useMemo } from 'react';
import { useSelector } from 'react-redux';
import type { MenuGroup } from '@config/menuData';
import { getVisibleMenuItems } from '@config/menuData';
import { useInstalledApps } from '@/hooks/useInstalledApps';

export interface AppLinkItem {
  group: MenuGroup;
  links: string[];
  to?: string;
}

export function useVisibleMenu() {
  const session = useSelector((state: any) => state.auth.session);
  // Установленные приложения: неустановленные скрываются из лаунчера/меню и
  // из шапки (их виджеты били бы в закрытые роуты).
  const { installed, isInstalled } = useInstalledApps();

  const menuItems = useMemo(
    () =>
      getVisibleMenuItems(
        session?.user_id?.role_ids || [],
        session?.user_id?.is_admin || false,
        session?.user_id?.workspace_id?.app_keys ?? null,
        installed,
      ),
    [
      session?.user_id?.role_ids,
      session?.user_id?.is_admin,
      session?.user_id?.workspace_id,
      installed,
    ],
  );

  const appLinks: AppLinkItem[] = useMemo(
    () =>
      menuItems.map(group => {
        const links =
          group.submenus?.flatMap(item =>
            item.type === 'category'
              ? item.submenus.map(child => child.to)
              : [item.to],
          ) ?? [];
        return { group, links, to: group.to ?? links[0] };
      }),
    [menuItems],
  );

  const availablePaths = useMemo(
    () => appLinks.flatMap(({ to, links }) => (to ? [to, ...links] : links)),
    [appLinks],
  );

  return { menuItems, appLinks, availablePaths, isInstalled };
}

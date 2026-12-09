/**
 * Дерево меню навигации. Единственный источник правды.
 *
 * Как пользоваться:
 *   { model: 'contact' }                        — ссылка на модель из modelsConfig
 *   { to: '/chat', id, labelKey, label? }       — произвольная ссылка
 *   { id, Icon, labelKey, submenus: [...] }     — подкатегория (вложенный список)
 *   { group: 'communication', submenus: [...] } — корневая группа (из MenuGroups)
 *
 * Чтобы добавить пункт — впишите в нужную группу/категорию.
 * Чтобы перенести — переставьте строку.
 * Чтобы скрыть — удалите строку.
 *
 * Вся инфраструктура (типы, резолверы, buildMenu, getVisibleMenuItems)
 * вынесена в menuHelpers.tsx — здесь только конфигурация.
 */

import {
  IconShieldLock,
  IconSettings,
  IconUsers,
  IconComponents,
} from '@tabler/icons-react';

import {
  buildMenu,
  getVisibleMenuItems as _getVisibleMenuItems,
  type GroupConfig,
  type InstalledAppsFilter,
  type MenuGroup,
  type MenuCategory,
  type MenuSimple,
} from '../components/NavbarMenu/menuHelpers';

import { RoleRecord } from '@/types/records';

// Реэкспорт типов и type-guards — чтобы существующие импорты из menuData
// продолжали работать без изменений.
export type { MenuGroup, MenuCategory, MenuSimple, InstalledAppsFilter };
export {
  isMenuGroup,
  isMenuCategory,
  isMenuSimple,
} from '../components/NavbarMenu/menuHelpers';

/* ============================================================
 * ДЕРЕВО МЕНЮ
 * ============================================================ */

const menuTree: GroupConfig[] = [
  {
    group: 'video_generation',
    submenus: [
      {
        model: 'video_generation',
        requiredApp: 'video_generation',
        visibleForRoles: ['system_admin', 'video_generation_viewer', 'video_generation_operator'],
      },
      {
        id: 'neurocreator_settings',
        Icon: IconSettings,
        labelKey: 'video_generation:menu.settings',
        defaultCollapsed: true,
        submenus: [
          { model: 'video_minimax_settings', adminOnly: true, requiredApp: 'video_minimax' },
          { model: 'video_kling_settings', adminOnly: true, requiredApp: 'video_kling' },
        ],
      },
    ],
  },
  {
    group: 'communication',
    submenus: [
      // Разделы и фильтры чатов — квадраты сайдбара и чипы над списком.
      {
        id: 'menu_chat',
        to: '/chat',
        label: 'Чаты',
        labelKey: 'chat:menu.chats',
      },
      {
        id: 'menu_chat_bots',
        to: '/chat-bots',
        label: 'Чат-боты',
        labelKey: 'chat:menu.bots',
        visibleForRoles: ['system_admin'],
      },
      // Контакты — прямой доступ из раздела "Общение".
      {
        id: 'category_comm_settings',
        Icon: IconSettings,
        label: 'Настройки',
        labelKey: 'chat:menu.settings',
        defaultCollapsed: true,
        visibleForRoles: ['system_admin'] as string[],
        submenus: [
          { model: 'chat_connector' },
          {
            id: 'menu_turn',
            to: '/turn',
            label: 'Релей звонков (TURN)',
            labelKey: 'chat:menu.turn',
          },
          { model: 'chat_folder' },
          { model: 'chat_external_account' },
          { model: 'chat_external_chat' },
          { model: 'chat_external_message' },
        ],
      },
    ],
  },

  {
    group: 'stock',
    submenus: [
      { model: 'products' }, { model: 'category' }, { model: 'uom' },
      {
        id: 'moroz_catalog', label: 'Видеосюжеты', Icon: IconSettings,
        adminOnly: true, requiredApp: 'moroz_orders',
        submenus: [
          { id: 'moroz_story', to: '/moroz_story', label: 'Сюжеты' },
          { id: 'moroz_bundle', to: '/moroz_bundle', label: 'Комплекты' },
          { id: 'moroz_story_example', to: '/moroz_story_example', label: 'Примеры' },
        ],
      },
      {
        id: 'moroz_intake', label: 'Приём заказов', Icon: IconSettings,
        adminOnly: true, requiredApp: 'moroz_orders',
        submenus: [
          { id: 'moroz_channel', to: '/moroz_channel', label: 'Каналы заказов' },
          { id: 'moroz_moderator', to: '/moroz_moderator', label: 'Модераторы Telegram' },
        ],
      },
    ],
  },

  {
    group: 'contacts',
    submenus: [
      { model: 'partners' },
      { model: 'contact' },
      { model: 'contact_type' },
    ],
  },

  {
    group: 'crm',
    submenus: [
      { model: 'leads' },
      { model: 'lead_funnel' },
      { model: 'lead_stage' },
      { model: 'team_crm' },
    ],
  },

  {
    group: 'projects',
    submenus: [
      { model: 'tasks' },
      { model: 'project' },
      {
        id: 'category_proj_settings',
        Icon: IconSettings,
        label: 'Настройки',
        labelKey: 'tasks:menu.settings',
        defaultCollapsed: true,
        submenus: [{ model: 'task_stage' }, { model: 'task_tag' }],
      },
    ],
  },

  {
    group: 'activity',
    submenus: [
      { model: 'activity' },
      {
        id: 'category_activity_settings',
        Icon: IconSettings,
        label: 'Настройки',
        labelKey: 'common:menu.settings',
        defaultCollapsed: true,
        submenus: [{ model: 'activity_type' }],
      },
    ],
  },

  {
    group: 'sales',
    submenus: [
      { model: 'sales' },
      // { model: 'sale_line' },
      { model: 'sale_funnel' },
      { model: 'sale_stage' },
      { model: 'tax' },
      { model: 'contract' },
    ],
  },

  {
    group: 'marketing',
    submenus: [
      { model: 'marketing_publication' },
      { model: 'marketing_rule' },
      { model: 'marketing_video' },
      { model: 'marketing_channel' },
    ],
  },

  {
    group: 'telephony',
    submenus: [
      {
        id: 'menu_calls',
        to: '/call',
        label: 'Звонки',
        labelKey: 'common:menu.calls',
      },
      {
        id: 'menu_phone_numbers',
        to: '/phone_number',
        label: 'Номера',
        labelKey: 'common:menu.phoneNumbers',
      },
      {
        id: 'menu_call_events',
        to: '/asterisk_log',
        label: 'События',
        labelKey: 'common:menu.callEvents',
      },
    ],
  },

  {
    // Личный кабинет маркетплейса: каталог (публичная страница), свои
    // приложения, покупки, статистика поставщика, счёт для выплат.
    group: 'marketplace',
    submenus: [
      {
        id: 'menu_marketplace_catalog',
        to: '/market',
        label: 'Каталог',
        labelKey: 'marketplace:menu.catalog',
      },
      { model: 'marketplace_app' },
      { model: 'marketplace_purchase' },
      {
        id: 'menu_marketplace_stats',
        to: '/marketplace/stats',
        label: 'Статистика',
        labelKey: 'marketplace:menu.stats',
      },
      {
        id: 'menu_marketplace_vendor',
        to: '/marketplace/vendor',
        label: 'Счёт для выплат',
        labelKey: 'marketplace:menu.vendor',
      },
    ],
  },

  {
    group: 'files',
    submenus: [
      { model: 'attachments' },
      { model: 'attachments_storage' },
      { model: 'attachments_route' },
      { model: 'attachments_cache' },
    ],
  },

  {
    group: 'settings',
    submenus: [
      {
        id: 'category_users',
        Icon: IconUsers,
        label: 'Пользователи',
        labelKey: 'users:menu.users',
        submenus: [
          { model: 'users' },
          { model: 'company' },
          { model: 'workspace' },
        ],
      },
      {
        id: 'category_security',
        Icon: IconShieldLock,
        label: 'Безопасность',
        labelKey: 'security:menu.security',
        submenus: [
          { model: 'roles' },
          { model: 'rules' },
          { model: 'access_list' },
          { model: 'sessions' },
        ],
      },
      {
        id: 'category_other',
        Icon: IconComponents,
        label: 'Прочее',
        labelKey: 'security:menu.other',
        submenus: [
          // Страница установки/удаления приложений (fara_apps), а не
          // generic-список модели apps.
          {
            id: 'menu_apps',
            to: '/apps',
            label: 'Приложения',
            labelKey: 'security:menu.apps',
          },
          { model: 'language' },
          { model: 'models' },
          { model: 'cron_job' },
          { model: 'saved_filters' },
          { model: 'column_settings' },
          { model: 'form_settings' },
          { model: 'system_settings' },
          {
            id: 'menu_mcp_tokens',
            to: '/mcp/tokens',
            label: 'MCP → Токены',
            labelKey: 'mcp:menu',
            adminOnly: true,
          },
          { model: 'report_template' },
        ],
      },
    ],
  },
];

/* ============================================================
 * ЭКСПОРТЫ
 * ============================================================ */

export const items: MenuGroup[] = buildMenu(menuTree);

// Обёртка: сохраняем прежнюю сигнатуру (userRoles, isAdmin) для совместимости
// с существующими вызывающими компонентами.
export function getVisibleMenuItems(
  userRoles: RoleRecord[] = [],
  isAdmin: boolean = false,
  workspaceAppKeys: string[] | null = null,
  installed: InstalledAppsFilter | null = null,
): MenuGroup[] {
  return _getVisibleMenuItems(
    items,
    userRoles,
    isAdmin,
    workspaceAppKeys,
    installed,
  );
}

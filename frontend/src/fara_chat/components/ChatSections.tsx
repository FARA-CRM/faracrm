import { useState } from 'react';
import { ActionIcon, Box, Menu } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import {
  IconDotsVertical,
  IconFolder,
  IconPencil,
  IconPlus,
  IconTrash,
} from '@tabler/icons-react';
import { useDeleteBulkMutation, useSearchQuery } from '@/services/api/crudApi';
import {
  ChatFolder,
  useGetFolderUnreadQuery,
} from '@/services/api/chat';
import { useChatFilter } from '../hooks/useChatFilter';
import { SECTION_META } from '../sections';
import { NavigationOrderModal } from '@/components/NavigationOrderModal';
import { FolderModal } from './FolderModal';
import classes from './ChatSections.module.css';


// Общая папка = без владельца (user_id NULL): её правит только администратор.
function isShared(folder: ChatFolder): boolean {
  const owner = folder.user_id;
  return owner == null || (typeof owner === 'object' && owner.id == null);
}

interface TileProps {
  icon: React.ReactNode;
  label: string;
  title?: string;
  unread?: number;
  active?: boolean;
  className?: string;
  onClick: () => void;
  /** Поверх квадрата, но не внутри кнопки — например меню папки. */
  children?: React.ReactNode;
}

function Tile({
  icon,
  label,
  title,
  unread = 0,
  active,
  className,
  onClick,
  children,
}: TileProps) {
  // Обычная кнопка, а не UnstyledButton: в production-сборке CSS этого
  // чанка идёт раньше стилей Mantine, и сброс UnstyledButton (font-size md,
  // padding 0) перебивал наш класс с той же специфичностью.
  return (
    <Box className={classes.tileWrap}>
      <button
        type="button"
        className={`${classes.tile} ${className ?? ''}`}
        data-active={active || undefined}
        title={title ?? label}
        aria-label={title}
        onClick={onClick}>
        {icon}
        <span className={classes.label}>{label}</span>
      </button>
      {unread > 0 && (
        <span className={classes.badge}>{unread > 99 ? '99+' : unread}</span>
      )}
      {children}
    </Box>
  );
}

/**
 * Квадраты сайдбара чатов: разделы, ниже — папки пользователя и «+».
 * В сайдбаре — колонкой, на мобильном — полосой над списком (CSS).
 */
export function ChatSections() {
  const { t } = useTranslation('chat');
  const { filter, open, sectionOrder, hiddenSections, visibleSections, savePreferences } = useChatFilter();
  const [orderEditorOpen, setOrderEditorOpen] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<ChatFolder | null>(null);

  const { data: foldersData } = useSearchQuery({
    model: 'chat_folder',
    fields: ['id', 'name', 'sequence', 'user_id', 'domain'],
    filter: [],
    sort: 'sequence',
    order: 'asc',
    limit: 100,
  });
  const folders = (foldersData?.data as unknown as ChatFolder[]) || [];
  const [deleteBulk] = useDeleteBulkMutation();

  // Бейджи считаются на бэке на лету. refetchOnMountOrArgChange обязателен:
  // запрос обновляется инвалидацией тега FOLDER_UNREAD, а она срабатывает
  // только при активной подписке — без флага после возврата на страницу
  // RTK отдавал бы устаревший кэш, и бейджи отставали от верхнего бабла.
  const { data: unreadData } = useGetFolderUnreadQuery(undefined, {
    refetchOnMountOrArgChange: true,
  });
  const unread = unreadData?.data;

  const openEditor = (folder: ChatFolder | null) => {
    setEditing(folder);
    setModalOpen(true);
  };

  const handleDelete = (folder: ChatFolder) => {
    deleteBulk({ model: 'chat_folder', ids: [folder.id] });
    if (filter.folder_id === folder.id) open({ section: visibleSections[0] });
  };

  return (
    <Box className={classes.rail}>
      {visibleSections.map(section => {
        const { Icon, color, label } = SECTION_META[section];
        return (
          <Tile
            key={section}
            icon={
              <Icon
                size={20}
                color={`var(--mantine-color-${color}-light-color)`}
              />
            }
            label={t(`sections.${section}`, label)}
            unread={unread?.sections[section]}
            active={filter.section === section}
            onClick={() => open({ section })}
          />
        );
      })}

      <Box className={classes.divider} />

      {folders.map(folder => {
        const active = filter.folder_id === folder.id;
        return (
          <Tile
            key={folder.id}
            icon={<IconFolder size={20} />}
            label={folder.name}
            unread={unread?.folders[String(folder.id)]}
            active={active}
            onClick={() => open({ folder_id: folder.id })}>
            {/* Изменить/удалить — у открытой своей папки. */}
            {active && !isShared(folder) && (
              <Menu position="right-start" withinPortal shadow="md">
                <Menu.Target>
                  <ActionIcon
                    className={classes.menu}
                    variant="subtle"
                    size="xs"
                    title={t('options')}>
                    <IconDotsVertical size={12} />
                  </ActionIcon>
                </Menu.Target>
                <Menu.Dropdown>
                  <Menu.Item
                    leftSection={<IconPencil size={14} />}
                    onClick={() => openEditor(folder)}>
                    {t('edit', 'Изменить')}
                  </Menu.Item>
                  <Menu.Item
                    color="red"
                    leftSection={<IconTrash size={14} />}
                    onClick={() => handleDelete(folder)}>
                    {t('delete', 'Удалить')}
                  </Menu.Item>
                </Menu.Dropdown>
              </Menu>
            )}
          </Tile>
        );
      })}

      <Tile
        icon={<IconPlus size={20} />}
        label={t('newFolder', 'Новая папка')}
        className={classes.add}
        onClick={() => openEditor(null)}
      />

      <Tile
        icon={<IconPencil size={20} />}
        label={t('sectionOrder.edit')}
        title={t('sectionOrder.editTitle')}
        onClick={() => setOrderEditorOpen(true)}
      />

      {orderEditorOpen && (
        <NavigationOrderModal
          title={t('sectionOrder.title')}
          hint={t('sectionOrder.hint')}
          defaultLabel={t('sectionOrder.default')}
          items={sectionOrder.map(id => {
            const { Icon, color, label } = SECTION_META[id];
            return {
              id,
              label: t(`sections.${id}`, label),
              icon: <Icon size={18} color={`var(--mantine-color-${color}-light-color)`} />,
            };
          })}
          hidden={hiddenSections}
          onClose={() => setOrderEditorOpen(false)}
          onSave={(order, hidden) => {
            savePreferences(order, hidden);
            setOrderEditorOpen(false);
          }}
        />
      )}

      <FolderModal
        opened={modalOpen}
        onClose={() => setModalOpen(false)}
        folder={editing}
      />
    </Box>
  );
}

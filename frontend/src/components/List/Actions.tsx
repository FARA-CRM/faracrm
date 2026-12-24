import { useState } from 'react';
import type { ReactNode } from 'react';
import { Menu, Button, rem } from '@mantine/core';
import {
  IconTrash,
  IconPencil,
  IconFileSpreadsheet,
} from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { useDeleteBulkMutation } from '@/services/api/crudApi';
import { FaraRecord, GetListField } from '@/services/api/crudTypes';
import { MassActionModal } from './MassActionModal';

export type ExtraSelectionAction<RecordType extends FaraRecord = FaraRecord> = {
  label: string;
  minSelection: number;
  icon?: ReactNode;
  run: (records: RecordType[]) => void;
};

export function Actions<RecordType extends FaraRecord = FaraRecord>({
  resource,
  selectedIds,
  fields = [],
  massActions = false,
  extraSelectionActions,
  onClearSelection,
  onExport,
  onDeleteStart,
  onDeleteSuccess,
  onDeleteError,
}: {
  resource: string;
  selectedIds: RecordType[];
  /** Поля модели (из data.fields листа) — для выбора в массовом действии. */
  fields?: GetListField[];
  /** Показывать ли пункт массового действия. */
  massActions?: boolean;
  /** Дополнительные пункты меню над выделенными строками. */
  extraSelectionActions?: ExtraSelectionAction<RecordType>[];
  onClearSelection?: () => void;
  /** Экспорт выбранных строк в Excel; без колбэка пункта нет. */
  onExport?: () => void;
  onDeleteStart?: () => void;
  onDeleteSuccess?: (count: number, undo?: () => void) => void;
  onDeleteError?: () => void;
}) {
  const { t } = useTranslation('excel');
  const [deleteBulk] = useDeleteBulkMutation();
  const [massOpen, setMassOpen] = useState(false);
  const availableActions =
    extraSelectionActions?.filter(
      action => selectedIds.length >= action.minSelection,
    ) ?? [];

  const handleDelete = async () => {
    const count = selectedIds.length;
    const idsToDelete = selectedIds.map(obj => obj.id);

    onDeleteStart?.();
    onClearSelection?.();

    // Вызываем success сразу - optimistic update уже произошёл
    onDeleteSuccess?.(count);

    // Запрос идёт в фоне
    deleteBulk({
      model: resource,
      ids: idsToDelete,
    })
      .unwrap()
      .catch(() => {
        onDeleteError?.();
      });
  };

  return (
    <>
      <Menu shadow="md" width={220}>
        <Menu.Target>
          <Button>Actions</Button>
        </Menu.Target>

        <Menu.Dropdown>
          {(massActions || onExport || availableActions.length > 0) && (
            <>
              <Menu.Label>Массовые действия</Menu.Label>
              {availableActions.map(action => (
                <Menu.Item
                  key={action.label}
                  leftSection={action.icon}
                  onClick={() => action.run(selectedIds)}>
                  {action.label}
                </Menu.Item>
              ))}
              {onExport && (
                <Menu.Item
                  leftSection={
                    <IconFileSpreadsheet
                      style={{ width: rem(14), height: rem(14) }}
                    />
                  }
                  onClick={onExport}>
                  {t('exportSelected', { count: selectedIds.length })}
                </Menu.Item>
              )}
              {massActions && (
                <Menu.Item
                  leftSection={
                    <IconPencil style={{ width: rem(14), height: rem(14) }} />
                  }
                  onClick={() => setMassOpen(true)}>
                  Изменить поле ({selectedIds.length})
                </Menu.Item>
              )}
              <Menu.Divider />
            </>
          )}

          <Menu.Label>Danger zone</Menu.Label>
          <Menu.Item
            onClick={handleDelete}
            color="red"
            leftSection={
              <IconTrash style={{ width: rem(14), height: rem(14) }} />
            }>
            Delete records ({selectedIds.length})
          </Menu.Item>
        </Menu.Dropdown>
      </Menu>

      {massActions && (
        <MassActionModal
          opened={massOpen}
          onClose={() => setMassOpen(false)}
          model={resource}
          fields={fields}
          selectedIds={selectedIds}
          onDone={() => {
            setMassOpen(false);
            onClearSelection?.();
          }}
        />
      )}
    </>
  );
}

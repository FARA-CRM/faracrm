import { useState, type ReactNode } from 'react';
import { ActionIcon, Badge, Button, Group, Modal, Paper, ScrollArea, Stack, Switch, Text } from '@mantine/core';
import {
  closestCenter,
  DndContext,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core';
import {
  arrayMove,
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { IconGripVertical } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';

interface NavigationItem<Id extends string> {
  id: Id;
  label: string;
  icon: ReactNode;
}

function SortableRow({ item, defaultLabel, visible, canHide, onToggle }: {
  item: NavigationItem<string>;
  defaultLabel?: string;
  visible: boolean;
  canHide: boolean;
  onToggle: () => void;
}) {
  const { t } = useTranslation('chat');
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } =
    useSortable({ id: item.id });

  return (
    <Paper ref={setNodeRef} withBorder p="xs" style={{
      transform: CSS.Transform.toString(transform && { ...transform, x: 0 }),
      transition,
      position: 'relative',
      zIndex: isDragging ? 1 : undefined,
    }}>
      <Group gap="xs" wrap="nowrap">
        <ActionIcon
          ref={setActivatorNodeRef}
          variant="subtle"
          color="gray"
          style={{ cursor: 'grab', touchAction: 'none' }}
          {...attributes}
          {...listeners}
          aria-label={t('sectionOrder.drag', { name: item.label })}>
          <IconGripVertical size={18} />
        </ActionIcon>
        {item.icon}
        <Text size="sm" style={{ flex: 1 }}>{item.label}</Text>
        {defaultLabel && <Badge variant="light">{defaultLabel}</Badge>}
        <Switch
          checked={visible}
          disabled={visible && !canHide}
          onChange={onToggle}
          aria-label={t('sectionOrder.visibility', { name: item.label })}
        />
      </Group>
    </Paper>
  );
}

export function NavigationOrderModal<Id extends string>({
  items, hidden, title, hint, defaultLabel, onSave, onClose,
}: {
  items: NavigationItem<Id>[];
  hidden: Id[];
  title: string;
  hint: string;
  defaultLabel?: string;
  onSave: (order: Id[], hidden: Id[]) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation('common');
  const [draft, setDraft] = useState(items);
  const [hiddenDraft, setHiddenDraft] = useState(hidden);
  const visible = draft.filter(item => !hiddenDraft.includes(item.id));
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  function moveItem({ active, over }: DragEndEvent) {
    if (!over || active.id === over.id) return;
    setDraft(current => arrayMove(
      current,
      current.findIndex(item => item.id === active.id),
      current.findIndex(item => item.id === over.id),
    ));
  }

  return (
    <Modal opened onClose={onClose} title={title} centered scrollAreaComponent={ScrollArea.Autosize}>
      <Stack>
        <Text size="sm" c="dimmed">{hint}</Text>
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={moveItem}>
          <SortableContext items={draft.map(item => item.id)} strategy={verticalListSortingStrategy}>
            <Stack gap="xs">
              {draft.map(item => (
                <SortableRow
                  key={item.id}
                  item={item}
                  defaultLabel={item.id === visible[0]?.id ? defaultLabel : undefined}
                  visible={!hiddenDraft.includes(item.id)}
                  canHide={visible.length > 1}
                  onToggle={() => setHiddenDraft(current => current.includes(item.id)
                    ? current.filter(id => id !== item.id)
                    : [...current, item.id])}
                />
              ))}
            </Stack>
          </SortableContext>
        </DndContext>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>{t('cancel')}</Button>
          <Button onClick={() => onSave(draft.map(item => item.id), hiddenDraft)}>{t('save')}</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

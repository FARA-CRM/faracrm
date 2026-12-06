import { useState } from 'react';
import { ActionIcon, Badge, Button, Group, Modal, Paper, Stack, Text } from '@mantine/core';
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
import type { ChatSection } from '@/services/api/chat';
import { SECTION_META } from '../sections';

function SectionRow({ section, first }: { section: ChatSection; first: boolean }) {
  const { t } = useTranslation('chat');
  const { Icon, color, label } = SECTION_META[section];
  const name = t(`sections.${section}`, label);
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } =
    useSortable({ id: section });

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
          aria-label={t('sectionOrder.drag', { name })}>
          <IconGripVertical size={18} />
        </ActionIcon>
        <Icon size={18} color={`var(--mantine-color-${color}-light-color)`} />
        <Text size="sm" style={{ flex: 1 }}>{name}</Text>
        {first && <Badge variant="light">{t('sectionOrder.default')}</Badge>}
      </Group>
    </Paper>
  );
}

export function ChatSectionOrderModal({
  order,
  onSave,
  onClose,
}: {
  order: ChatSection[];
  onSave: (order: ChatSection[]) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation('chat');
  const [draft, setDraft] = useState(order);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  function moveSection({ active, over }: DragEndEvent) {
    if (!over || active.id === over.id) return;
    setDraft(current => arrayMove(
      current,
      current.indexOf(active.id as ChatSection),
      current.indexOf(over.id as ChatSection),
    ));
  }

  return (
    <Modal opened onClose={onClose} title={t('sectionOrder.title')} centered>
      <Stack>
        <Text size="sm" c="dimmed">{t('sectionOrder.hint')}</Text>
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={moveSection}>
          <SortableContext items={draft} strategy={verticalListSortingStrategy}>
            <Stack gap="xs">
              {draft.map((section, index) => (
                <SectionRow key={section} section={section} first={index === 0} />
              ))}
            </Stack>
          </SortableContext>
        </DndContext>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>{t('common:cancel')}</Button>
          <Button onClick={() => onSave(draft)}>{t('common:save')}</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

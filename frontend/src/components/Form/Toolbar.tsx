import { Group, Text, ThemeIcon } from '@mantine/core';
import { FaraRecord } from '@/services/api/crudTypes';
import { ButtonUpdate } from './ButtonUpdate';
import { ButtonCreate } from './ButtonCreate';
import { useFormContext } from './FormContext';
import { UseFormReturnType } from '@mantine/form';
import { ViewSwitcher, ViewType } from '@/components/ViewSwitcher';
import {
  BackToListButton,
  RecordPager,
  useBackToList,
} from '@/components/RecordNav';
import { useCallback, useMemo, useState, useRef, ReactNode } from 'react';
import { FormPanelsBadges, PanelType } from './Panels';
import { IconCheck } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { PrintButton } from './PrintButton';
import { useExtensions } from '@/shared/extensions';
import classes from './Toolbar.module.css';

export const Toolbar = ({
  model,
  id,
  embedded,
  hideViewSwitcher,
  hideRecordNavigation,
  isCreateForm,
  // fieldsClient,
  parentFieldName,
  parentForm,
  parentId,
  relatedFieldO2M,
  modalClose,
  onCreated,
  actions,
  activePanel,
  openedPanels,
  recordTitle,
  onTogglePanel,
}: {
  model: string;
  id?: string;
  embedded?: boolean;
  hideViewSwitcher?: boolean;
  hideRecordNavigation?: boolean;
  isCreateForm: boolean;
  // fieldsClient: Field[];
  parentFieldName?: string;
  parentForm?: UseFormReturnType<FaraRecord>;
  parentId?: number;
  relatedFieldO2M?: string;
  modalClose?: () => void;
  onCreated?: (record: FaraRecord) => void;
  actions?: ReactNode;
  activePanel?: PanelType;
  openedPanels?: PanelType[];
  recordTitle?: string;
  onTogglePanel?: (panel: PanelType) => void;
}) => {
  const { t } = useTranslation('common');
  const form = useFormContext();
  const backToList = useBackToList(model);
  const [showSaved, setShowSaved] = useState(false);
  const timeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const handleSaveSuccess = useCallback(() => {
    setShowSaved(true);
    if (timeoutRef.current) clearTimeout(timeoutRef.current);
    timeoutRef.current = setTimeout(() => setShowSaved(false), 2000);
  }, []);

  // Получаем доступные views из localStorage (сохраняются ModelView)
  const availableViews = useMemo<ViewType[]>(() => {
    const saved = localStorage.getItem(`availableViews_${model}`);
    if (saved) {
      try {
        return JSON.parse(saved);
      } catch {
        return ['list', 'form'];
      }
    }
    return ['list', 'form'];
  }, [model]);

  // Переключение вида с формы: запоминаем выбранный вид и возвращаемся к
  // нему с восстановлением состояния (фильтры, страница) — так же, как
  // кнопка «К списку».
  const handleViewChange = useCallback(
    (newView: ViewType) => {
      if (newView === 'form') return;
      localStorage.setItem(`viewType_${model}`, newView);
      backToList();
    },
    [model, backToList],
  );

  // Не показываем ViewSwitcher если это модальная форма или вложенная форма
  const showViewSwitcher = !embedded && !modalClose && !parentForm;

  // Показываем панели (активности, сообщения, вложения) для существующих записей
  const showPanels =
    !isCreateForm && id && !modalClose && !parentForm && onTogglePanel;

  // Кнопки модулей ('inside:Toolbar', напр. «Заказы» и «Лиды» у партнёра)
  // уводят в другой список — только у самостоятельной сохранённой записи
  const moduleButtons = useExtensions('inside:Toolbar');
  const showModuleButtons = !isCreateForm && id && showViewSwitcher;

  // Раскладка блоков nav / base / custom / views — Toolbar.module.css
  return (
    <div className={classes.toolbar} data-record-card={recordTitle ? true : undefined} data-compact={hideViewSwitcher || undefined}>
      <div className={classes.bar}>
        <div className={classes.nav}>
          {/* Навигация по записям: «К списку» и пейджер по выборке, из
            которой открыта форма (без контекста пейджер не рендерится).
            Только у самостоятельной формы — не в попапе и не во вложенной. */}
          {showViewSwitcher && !hideRecordNavigation && (
            <>
              <BackToListButton model={model} />
              <RecordPager />
            </>
          )}

          {recordTitle && <Text component="h1" size="lg" fw={700} className={classes.recordTitle}>{recordTitle}</Text>}

          {form.isDirty() ? (
            !!isCreateForm ? (
              <ButtonCreate
                model={model}
                parentFieldName={parentFieldName}
                parentForm={parentForm}
                modalClose={modalClose}
                parentId={parentId}
                relatedFieldO2M={relatedFieldO2M}
                onCreated={onCreated}
              />
            ) : (
              !!id && (
                <ButtonUpdate
                  model={model}
                  id={id}
                  // fields={fieldsClient}
                  parentId={parentId}
                  relatedFieldO2M={relatedFieldO2M}
                  onSaveSuccess={handleSaveSuccess}
                />
              )
            )
          ) : (
            showSaved && (
              <Group gap={4}>
                <ThemeIcon size="xs" color="green" variant="light">
                  <IconCheck size={12} />
                </ThemeIcon>
                <Text size="sm" c="green">
                  {t('saved')}
                </Text>
              </Group>
            )
          )}
        </div>

        <div className={classes.base}>
          {/* Полиморфные панели: иконки-бейджи */}
          {showPanels && (
            <FormPanelsBadges
              resModel={model}
              resId={Number(id)}
              activePanel={activePanel ?? null}
              openedPanels={openedPanels}
              onToggle={onTogglePanel!}
            />
          )}

          {/* «Печать» — у любой сохранённой записи; что печатать, подсказывают
              модули (registerPrintProvider), без пунктов кнопки нет */}
          {!isCreateForm && id && <PrintButton model={model} recordId={id} />}
        </div>

        <div className={classes.custom}>
          {/* Custom actions from individual forms */}
          {!isCreateForm && id && actions}

          {showModuleButtons && moduleButtons.map((Ext, i) => <Ext key={i} />)}
        </div>

        {showViewSwitcher && !hideViewSwitcher && (
          <div className={classes.views}>
            <ViewSwitcher
              value="form"
              compactOnNarrow={!!recordTitle}
              onChange={handleViewChange}
              availableViews={availableViews}
            />
          </div>
        )}
      </div>
    </div>
  );
};

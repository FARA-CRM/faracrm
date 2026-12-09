import { useTranslation } from 'react-i18next';
import { RecordRelatedPanels } from './Panels/RecordRelatedPanels';
import recordClasses from './RecordForm.module.css';
import {
  BaseQueryFn,
  TypedUseQueryHookResult,
} from '@reduxjs/toolkit/query/react';
import { useLocation, useParams } from 'react-router-dom';
import { useForm, UseFormReturnType } from '@mantine/form';

import { useEffect, useMemo, useState, useCallback, type ComponentType, type ReactNode } from 'react';
import { Alert, Box, Button, Center, Drawer, Loader } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import {
  useReadDefaultValuesQuery,
  useReadQuery,
} from '@/services/api/crudApi';
import {
  FaraRecord,
  ReadDefaultValuesParams,
  ReadDefaultValuesResult,
  ReadParams,
  ReadResult,
  GetFormField,
} from '@/services/api/crudTypes';
import { FormFieldsContext, FormProvider } from './FormContext';
import { FormSettingsProvider, LabelPosition } from './FormSettingsContext';
import {
  getChildrenRecursive,
  getComponentsFromChildren,
  getFieldLabels,
} from './utils';
import { Toolbar } from './Toolbar';
import { useOnchange } from './hooks/useOnchange';
import { getExtensionFields, ExtensionsContext } from '@/shared/extensions';
import { useModelExtensions } from '@/shared/extensions/useModelExtensions';
import { FormPanelSide, PanelType } from './Panels';
import { FormWrap } from './FormWrap';
import { useTrackUnsavedForm } from './unsavedForms';
import { useFormFieldProviders, withRequired } from './formFieldProviders';

export interface RecordFormLayoutProps {
  recordId: string;
  record?: FaraRecord;
  loadFailed: boolean;
  toolbar: ReactNode;
  form: ReactNode;
}

export const Form = <RecordType extends FaraRecord>({
  model,
  embeddedRecordId,
  recordLayout: RecordLayout,
  recordCards = false,
  isCreateForm,
  createPrefill,
  parentFieldName,
  parentForm,
  modalClose,
  onCreated,
  children,
  parentId,
  relatedFieldO2M,
  labelPosition = 'left',
  labelWidth = 160,
  actions,
  pollingInterval,
}: {
  model: string;
  embeddedRecordId?: string;
  recordCards?: boolean;
  recordLayout?: ComponentType<RecordFormLayoutProps>;
  isCreateForm?: boolean;
  createPrefill?: Partial<RecordType>;
  parentFieldName?: string;
  parentForm?: UseFormReturnType<FaraRecord>;
  parentId?: number;
  relatedFieldO2M?: string;
  modalClose?: () => void;
  /** Быстрое создание Many2one из попапа: вернуть созданную запись. */
  onCreated?: (record: FaraRecord) => void;
  children: React.ReactNode;
  labelPosition?: LabelPosition;
  labelWidth?: number | string;
  actions?: React.ReactNode;
  pollingInterval?: number;
}) => {
  const { t } = useTranslation('common');
  const { pathname } = useLocation();
  const [fieldsServer, setFieldsServer] = useState<
    Record<string, GetFormField>
  >({});
  const { id: routeId } = useParams<{ id: string }>();
  const id = embeddedRecordId ?? routeId;
  isCreateForm = !!isCreateForm || (!embeddedRecordId && (id === undefined || pathname.includes('/create')));
  // здесь проверить условие one2many и many2many
  // для добавления вложенных полей
  // форма отправляет список полей в запросе
  // console.log(isCreateForm, 'isCreateForm');
  // const fieldsClient = useMemo(() => {
  //   return (
  //     Children.map(children, field => {
  //       if (!isValidElement(field)) {
  //         // Игнорируем не элементы или элементы не Модели
  //         return {} as Field;
  //       }
  //       return { name: field.props.name, type: field.type.name } as Field;
  //     }) || []
  //   );
  // }, [children]);

  // Модули-расширения из config: ждём их загрузки, чтобы поля расширений
  // попали в запрос записи (см. useModelExtensions).
  const extensionsLoaded = useModelExtensions(model);

  // Собираем список полей из children + из расширений
  const { childrenFields, layoutFields } = useMemo(() => {
    let childrenFields = getChildrenRecursive(children);
    // в режиме создания из другой формы
    // удаляем relatedFieldO2M поле
    // так как оно привяжется автоматически, заполнять не надо
    if (isCreateForm)
      childrenFields = childrenFields.filter(item => item !== relatedFieldO2M);

    // После загрузки расширений добавляем их поля
    if (extensionsLoaded) {
      const extensionFields = getExtensionFields(model);
      for (const field of extensionFields) {
        if (!childrenFields.includes(field)) {
          childrenFields.push(field);
        }
      }
    }

    const layoutFields = childrenFields.map(item =>
      typeof item === 'string' ? item : Object.keys(item)[0],
    );
    return { childrenFields, layoutFields };
  }, [children, model, extensionsLoaded]);

  // Поля от модулей ('provide:FormFields', напр. зона студии): форма их
  // запрашивает, рисует их сам модуль обёрткой разметки ('wrap:Form').
  const provided = useFormFieldProviders(model, layoutFields, extensionsLoaded);
  const fieldsList = useMemo(
    () => [
      ...childrenFields,
      ...provided.fields.filter(name => !layoutFields.includes(name)),
    ],
    [childrenFields, layoutFields, provided.fields],
  );

  const params = {
    model,
    id,
    fields: fieldsList,
  } as ReadParams;

  // Ждём загрузки расширений перед запросом данных,
  // чтобы fieldsList содержал все поля включая поля из расширений
  const { data, isError, refetch } = useReadQuery(
    {
      ...params,
    },
    { skip: isCreateForm || !extensionsLoaded || !provided.ready, pollingInterval },
  ) as TypedUseQueryHookResult<ReadResult<RecordType>, ReadParams, BaseQueryFn>;

  const { data: dataDefault } = useReadDefaultValuesQuery(
    {
      ...params,
      fields: fieldsList,
    } as ReadParams,
    { skip: !isCreateForm || !extensionsLoaded || !provided.ready },
  ) as TypedUseQueryHookResult<
    ReadDefaultValuesResult<RecordType>,
    ReadDefaultValuesParams,
    BaseQueryFn
  >;

  const form = useForm<FaraRecord>({
    mode: 'uncontrolled',
    // initialValues: data || dataDefault,
    enhanceGetInputProps: payload => {
      // пока не инициализирована форма, все поля не доступны
      if (!payload.form.initialized || !Object.keys(fieldsServer).length) {
        return { disabled: true };
      }

      return {};
    },
    // onValuesChange: (values) => {
    //   // ✅ This will be called on every form values change
    //   console.log(values);
    // }
    // transformValues: values => ({
    //   fullName: `${values.firstName} ${values.lastName}`,
    //   age: Number(values.age) || 0,
    // }),
  });

  useTrackUnsavedForm(model, !!embeddedRecordId, form.isDirty);

  // Onchange хук - обрабатывает изменения полей с @onchange декоратором
  const { handleFieldChange, onchangeFields } = useOnchange(
    model,
    form,
    setFieldsServer,
  );

  // Panel state (активности / сообщения / вложения)
  const [activePanel, setActivePanel] = useState<PanelType>(null);
  const showPanels = !RecordLayout && !embeddedRecordId && !isCreateForm && id && !modalClose && !parentForm;
  type RelatedPanel = NonNullable<PanelType>;
  const [related, setRelated] = useState<{ id?: string; opened: RelatedPanel[]; visited: RelatedPanel[] }>({
    opened: [], visited: [],
  });
  const relatedForRecord = related.id === id ? related : { opened: [], visited: [] };
  const toggleRelated = (panel: PanelType) => {
    if (!panel) return;
    setRelated(previous => {
      const current = previous.id === id ? previous : { opened: [], visited: [] };
      return {
        id,
        opened: current.opened.includes(panel)
          ? current.opened.filter(item => item !== panel)
          : [...current.opened, panel],
        visited: current.visited.includes(panel) ? current.visited : [...current.visited, panel],
      };
    });
  };


  const handleTogglePanel = useCallback((panel: PanelType) => {
    setActivePanel(prev => (prev === panel ? null : panel));
  }, []);

  const handleClosePanel = useCallback(() => {
    setActivePanel(null);
  }, []);

  // console.log(form.getValues(), 'form.getValues()');
  useEffect(() => {
    // Even if data changes, form will be initialized only once
    let formData;
    if (data) {
      formData = data;
    } else if (dataDefault) {
      formData = dataDefault;
    }
    if (formData) {
      // required от поставщиков полей — дальше работают штатные
      // звёздочка и проверка в кнопках «Создать»/«Сохранить»
      setFieldsServer(withRequired(formData.fields, provided.required));
      form.reset();
      form.initialize(formData.data);
      form.setValues(formData.data);

      // O2M: при создании дочерней записи из формы родителя
      // устанавливаем FK на родителя сразу при инициализации,
      // чтобы пользователь видел заполненное поле (напр. sale_id).
      // parentId — ID существующего родителя, VirtualId — если родитель ещё не сохранён.
      // if (relatedFieldO2M && isCreateForm) {
      //   form.setValues({
      //     [relatedFieldO2M]: parentId ? { id: parentId } : { id: 'VirtualId' },
      //   });
      // }

      form.resetDirty(formData.data);
      // Prefilled values are explicit inputs, so create must submit them.
      if (isCreateForm && createPrefill) form.setValues(createPrefill);

    }
  }, [data, dataDefault, isCreateForm, createPrefill]);

  const fieldDefinitions = (data ?? dataDefault)?.fields;
  const childrenNew = useMemo(
    () => fieldDefinitions ? getComponentsFromChildren(children, fieldDefinitions, model) : [],
    [children, fieldDefinitions, model],
  );

  // Подписи из разметки — для списка незаполненных полей при сохранении
  const labels = useMemo(() => getFieldLabels(children), [children]);

  // Мемоизируем value контекста чтобы избежать лишних ре-рендеров
  // children (M2M, O2M таблицы) при изменении простых полей (name, login и т.д.)
  const formFieldsContextValue = useMemo(
    () => ({
      model,
      fields: fieldsServer,
      embeddedRecordId,
      compactLayout: !!RecordLayout,
      labels,
      setFields: setFieldsServer,
      handleFieldChange,
      onchangeFields,
      isCreateForm,
    }),
    [
      model,
      fieldsServer,
      embeddedRecordId,
      RecordLayout,
      labels,
      setFieldsServer,
      handleFieldChange,
      onchangeFields,
      isCreateForm,
    ],
  );

  // Mobile detection для панели: Drawer вместо inline
  const isMobile = useMediaQuery('(max-width: 575px)');

  const toolbar = (
    <Toolbar
      model={model}
      id={id}
      embedded={!!embeddedRecordId}
      hideViewSwitcher={!!RecordLayout}
      hideRecordNavigation={!!RecordLayout}
      isCreateForm={isCreateForm}
      // fieldsClient={fieldsClient}
      relatedFieldO2M={relatedFieldO2M}
      parentFieldName={parentFieldName}
      parentForm={parentForm}
      parentId={parentId}
      modalClose={modalClose}
      onCreated={onCreated}
      actions={actions}
      activePanel={activePanel}
      openedPanels={recordCards ? relatedForRecord.opened : undefined}
      recordTitle={recordCards ? String(data?.data?.name || t(isCreateForm ? 'newRecord' : 'record')) : undefined}
      onTogglePanel={showPanels ? (recordCards ? toggleRelated : handleTogglePanel) : undefined}
    />
  );
  const formBody = (
    !!Object.keys(fieldsServer).length && !!childrenNew.length && (
      <form>
        <FormWrap layoutFields={layoutFields}>
          {childrenNew}
        </FormWrap>
      </form>
    )
  );

  return (
    <FormFieldsContext.Provider value={formFieldsContextValue}>
      <FormSettingsProvider
        labelPosition={embeddedRecordId || RecordLayout || recordCards ? 'top' : labelPosition}
        labelWidth={labelWidth}>
        <FormProvider form={form}>
          <ExtensionsContext.Provider value={model}>
            {provided.providers}
            {RecordLayout && id ? (
              <RecordLayout recordId={id} record={data?.data} loadFailed={isError} toolbar={toolbar} form={formBody} />
            ) : recordCards ? (
              <div className={recordClasses.record}>
                {toolbar}
                <div className={recordClasses.body}>
                  <div className={recordClasses.fields}>{formBody}</div>
                  {showPanels && <RecordRelatedPanels model={model} id={Number(id)}
                    opened={relatedForRecord.opened} visited={relatedForRecord.visited} onClose={toggleRelated} />}
                </div>
              </div>
            ) : (
              <Box
                style={{ display: 'flex', height: '100%', overflow: 'hidden' }}>
                {/* Main form area */}
                <Box style={{ flex: 1, minWidth: 0, overflow: 'auto' }}>
                  {embeddedRecordId && !data ? (
                    isError ? (
                      <Alert color="red" m="sm" title="Не удалось загрузить запись">
                        <Button variant="default" size="xs" onClick={refetch}>Повторить</Button>
                      </Alert>
                    ) : (
                      <Center p="md" role="status" aria-label="Загрузка записи"><Loader size="sm" /></Center>
                    )
                  ) : (
                    <>{toolbar}{formBody}</>
                  )}
                </Box>

                {/* Side panel — mobile: bottom Drawer, desktop: inline resizable */}
                {showPanels &&
                  activePanel &&
                  (isMobile ? (
                    <Drawer
                      opened={!!activePanel}
                      onClose={handleClosePanel}
                      position="bottom"
                      size="85%"
                      withOverlay
                      overlayProps={{ backgroundOpacity: 0.35 }}
                      styles={{
                        content: { borderRadius: '16px 16px 0 0' },
                        body: {
                          padding: 0,
                          height: '100%',
                          display: 'flex',
                          flexDirection: 'column',
                        },
                      }}>
                      <FormPanelSide
                        resModel={model}
                        resId={Number(id)}
                        activePanel={activePanel}
                        onClose={handleClosePanel}
                      />
                    </Drawer>
                  ) : (
                    <FormPanelSide
                      resModel={model}
                      resId={Number(id)}
                      activePanel={activePanel}
                      onClose={handleClosePanel}
                    />
                  ))}
              </Box>
            )}
          </ExtensionsContext.Provider>
        </FormProvider>
      </FormSettingsProvider>
    </FormFieldsContext.Provider>
  );
};

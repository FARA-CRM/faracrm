import { useParams } from 'react-router-dom';
import { createFormContext } from '@mantine/form';
import { FaraRecord, GetFormField } from '@/services/api/crudTypes';
import { createContext, useContext, Dispatch, SetStateAction } from 'react';

// Form context для работы с формой
export const [FormProvider, useFormContext] = createFormContext<FaraRecord>();

// Объединённый контекст для полей и модели
export interface FormFieldsContextType {
  model: string;
  embeddedRecordId?: string;
  compactLayout?: boolean;
  fields: Record<string, GetFormField>;
  /** Подписи полей из разметки формы: имя → подпись */
  labels?: Record<string, string>;
  /** Функция для обновления полей (для динамических расширений) */
  setFields?: Dispatch<SetStateAction<Record<string, GetFormField>>>;
  /** Обработчик изменения поля с поддержкой onchange */
  handleFieldChange?: (fieldName: string, value: any) => Promise<void>;
  /** Поля с onchange обработчиками */
  onchangeFields?: string[];
  /** Форма в режиме создания. Нужно дочерним полям (напр. FieldContacts),
   *  чтобы НЕ подхватывать route-id как id текущей записи, когда форма
   *  создания открыта в попапе поверх маршрута с id (…/leads/5). */
  isCreateForm?: boolean;
}

export const FormFieldsContext = createContext<FormFieldsContextType>({
  model: '',
  fields: {},
});

// Хук для получения данных из контекста
export const useFormFields = () => useContext(FormFieldsContext);

export function useFormRecordId() {
  const { embeddedRecordId } = useFormFields();
  const { id } = useParams<{ id: string }>();
  return embeddedRecordId ?? id;
}

export const FormSectionPreferencesContext = createContext<{
  isOpen: (section: string, defaultOpened: boolean) => boolean;
  setOpen: (section: string, open: boolean) => void;
} | null>(null);

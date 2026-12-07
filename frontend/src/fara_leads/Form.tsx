import { useMemo } from 'react';
import { useLocation } from 'react-router-dom';
import { Form } from '@/components/Form/Form';
import { Field } from '@/components/List/Field';
import { ViewFormProps } from '@/route/type';
import type {
  LeadRecord,
  LeadStageRecord,
  TeamCrmRecord,
} from '@/types/records';
import {
  FormSection,
  FormRow,
  FormTabs,
  FormTab,
} from '@/components/Form/Layout';
import {
  IconUser,
  IconBuilding,
  IconTag,
  IconProgress,
  IconPalette,
} from '@tabler/icons-react';
import { FieldContacts } from '@/components/ContactsWidget';
import { CopyRecordButton } from '@/components/Form/CopyRecordButton';
import { CreateSaleButton } from './CreateSaleButton';

/**
 * Форма лида/возможности.
 * По аналогии с формой продаж: основные поля сверху (FormSection),
 * остальное — во вкладках (FormTabs).
 */
export function ViewFormLeads(props: ViewFormProps) {
  const { pathname, state } = useLocation();
  const createPrefill = useMemo(() => {
    const partner = state?.leadPartner;
    if (pathname !== '/leads/create' || !Number.isSafeInteger(partner?.id)
        || partner.id <= 0 || typeof partner.name !== 'string') return undefined;
    return { partner_id: { id: partner.id, name: partner.name } };
  }, [pathname, state]);
  return (
    <Form<LeadRecord>
      model="leads"
      createPrefill={props.modalClose ? undefined : createPrefill}
      {...props}
      actions={
        <>
          <CreateSaleButton />
          <CopyRecordButton />
        </>
      }>
      {/* Основная информация */}
      <FormSection title="Основная информация" icon={<IconUser size={18} />}>
        <FormRow cols={2}>
          <Field name="name" label="Название" />
          <Field name="type" label="Тип" />
        </FormRow>
        <FormRow cols={2}>
          <Field name="partner_id" label="Партнёр" quickCreate />
          {/* Контакты партнёра: parentField="partner_id" — владелец берётся
              из partner_id лида; фильтр контактов (partner_id) — из метаданных
              One2many. Здесь же иконка перехода в чат с партнёром. */}
          {/* <Field
            name="contact_ids"
            widget="contacts"
            label="Контакты"
            parentField="partner_id">
            <Field name="contact_type_id" />
            <Field name="name" />
            <Field name="is_primary" />
          </Field> */}
          <FieldContacts
            name="contact_ids"
            label="Контакты"
            parentField="partner_id"
            parentModel="partners"
          />
        </FormRow>
        <FormRow cols={3}>
          {/* Воронка — свой набор стадий и свой канбан. Смена воронки на
              бэкенде переводит лид на первую стадию новой воронки (см.
              funnel_mixin.py); стадии в списке — только этой воронки. */}
          <Field name="funnel_id" label="Воронка" quickCreate required />
          <Field
            name="stage_id"
            label="Стадия"
            filter={(values: Record<string, any>) => {
              const funnel = values.funnel_id;
              const funnelId =
                typeof funnel === 'object' ? funnel?.id : funnel;
              return funnelId ? [['funnel_id', '=', funnelId]] : [];
            }}
          />
          <Field name="user_id" label="Ответственный" />
        </FormRow>

        <FormRow cols={2}>
          <Field name="progress" label="Прогресс" widget="progress" />
        </FormRow>
      </FormSection>

      {/* Вкладки */}
      <FormTabs defaultTab="info">
        <FormTab
          name="info"
          label="Доп. информация"
          icon={<IconBuilding size={16} />}>
          <FormSection>
            <FormRow cols={2}>
              <Field name="company_id" label="Компания" />
              <Field name="website" label="Вебсайт" widget="charUrl" />
            </FormRow>
            <Field name="active" label="Активен" />
          </FormSection>
        </FormTab>

        <FormTab name="notes" label="Заметки" icon={<IconTag size={16} />}>
          <Field name="notes" label="Заметки" />
        </FormTab>
      </FormTabs>
    </Form>
  );
}

/**
 * Форма команды CRM
 */
export function ViewFormTeamCrm(props: ViewFormProps) {
  return (
    <Form<TeamCrmRecord> model="team_crm" {...props}>
      <FormSection title="Команда CRM" icon={<IconBuilding size={18} />}>
        <FormRow cols={2}>
          <Field name="name" label="Название" />
        </FormRow>
      </FormSection>
      {/* Участники команды. team_crm.update(user_ids) инвалидирует их сессии
          (publish_roles_changed) → пересчёт {{team_ids}} для доступа к чатам. */}
      <FormSection title="Пользователи" icon={<IconUser size={18} />}>
        <Field name="user_ids" showSelect label="Пользователи">
          <Field name="id" />
          <Field name="name" />
          <Field name="login" />
        </Field>
      </FormSection>
    </Form>
  );
}

/**
 * Форма стадии лида
 */
export function ViewFormLeadStage(props: ViewFormProps) {
  return (
    <Form<LeadStageRecord> model="lead_stage" {...props}>
      <FormSection title="Стадия" icon={<IconProgress size={18} />}>
        <FormRow cols={2}>
          <Field name="name" label="Название" />
          <Field name="sequence" label="Последовательность" />
        </FormRow>

        <FormRow cols={2}>
          {/* Воронка стадии: канбан выбранной воронки показывает только её
              стадии. Без воронки стадия не попадёт ни в одну доску. */}
          <Field name="funnel_id" label="Воронка" quickCreate required />
        </FormRow>

        <FormRow cols={2}>
          <Field name="progress_auto" label="Проставлять прогресс лидам" />
          <Field
            name="progress"
            label="Прогресс по умолчанию"
            widget="progress"
            enabledBy="progress_auto"
          />
        </FormRow>
      </FormSection>

      <FormSection title="Настройки" icon={<IconPalette size={18} />}>
        <FormRow cols={2}>
          <Field name="color" label="Цвет" widget="color" />
          <Field name="fold" label="Свёрнута в канбане" />
        </FormRow>
        <Field name="active" label="Активна" />
      </FormSection>
    </Form>
  );
}

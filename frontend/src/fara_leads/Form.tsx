import { useWorkspaceLayout } from '@/components/ModernTheme/ThemeContext';
import { useMemo } from 'react';
import { useLocation } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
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
  const recordCards = useWorkspaceLayout() && !props.modalClose && !props.parentForm && !props.embeddedRecordId;
  const { pathname, state } = useLocation();
  const createPrefill = useMemo(() => {
    const partner = state?.leadPartner;
    if (pathname !== '/leads/create' || !Number.isSafeInteger(partner?.id)
        || partner.id <= 0 || typeof partner.name !== 'string') return undefined;
    return { partner_id: { id: partner.id, name: partner.name } };
  }, [pathname, state]);
  const { t } = useTranslation('leads');
  return (
    <Form<LeadRecord>
      model="leads"
      createPrefill={props.modalClose ? undefined : createPrefill}
      {...props}
      recordCards={recordCards}
      actions={
        <>
          <CreateSaleButton />
          <CopyRecordButton />
        </>
      }>
      {/* Основная информация */}
      <FormSection presentation={recordCards ? 'details' : 'paper'} title={t('form.main')} icon={<IconUser size={18} />}>
        <FormRow cols={2}>
          <Field name="name" label={t('form.name')} />
          <Field name="type" label={t('leads.type')} />
        </FormRow>
        <FormRow cols={2}>
          <Field name="partner_id" label={t('leads.partner_id')} quickCreate />
          {/* Контакты партнёра: parentField="partner_id" — владелец берётся
              из partner_id лида; фильтр контактов (partner_id) — из метаданных
              One2many. Здесь же иконка перехода в чат с партнёром. */}
          {/* <Field
            name="contact_ids"
            widget="contacts"
            label={t('leads.contact_ids')}
            parentField="partner_id">
            <Field name="contact_type_id" />
            <Field name="name" />
            <Field name="is_primary" />
          </Field> */}
          <FieldContacts
            name="contact_ids"
            label={t('leads.contact_ids')}
            parentField="partner_id"
            parentModel="partners"
          />
        </FormRow>
        <FormRow cols={3}>
          {/* Воронка — свой набор стадий и свой канбан. Смена воронки на
              бэкенде переводит лид на первую стадию новой воронки (см.
              funnel_mixin.py); стадии в списке — только этой воронки. */}
          <Field name="funnel_id" label={t('leads.funnel_id')} quickCreate required />
          <Field
            name="stage_id"
            label={t('leads.stage_id')}
            filter={(values: Record<string, any>) => {
              const funnel = values.funnel_id;
              const funnelId =
                typeof funnel === 'object' ? funnel?.id : funnel;
              return funnelId ? [['funnel_id', '=', funnelId]] : [];
            }}
          />
          <Field name="user_id" label={t('leads.user_id')} />
        </FormRow>

        <FormRow cols={2}>
          <Field name="progress" label={t('leads.progress')} widget="progress" />
        </FormRow>
      </FormSection>

      {/* Вкладки */}
      <FormTabs defaultTab="info" presentation={recordCards ? 'sections' : 'tabs'}>
        <FormTab
          name="info"
          label={t('form.details')}
          icon={<IconBuilding size={16} />}>
          <FormSection>
            <FormRow cols={2}>
              <Field name="company_id" label={t('leads.company_id')} />
              <Field name="website" label={t('leads.website')} widget="charUrl" />
            </FormRow>
            <Field name="active" label={t('leads.active')} />
          </FormSection>
        </FormTab>

        <FormTab name="notes" label={t('leads.notes')} icon={<IconTag size={16} />}>
          <Field name="notes" label={t('leads.notes')} />
        </FormTab>
      </FormTabs>
    </Form>
  );
}

/**
 * Форма команды CRM
 */
export function ViewFormTeamCrm(props: ViewFormProps) {
  const { t } = useTranslation('leads');
  return (
    <Form<TeamCrmRecord> model="team_crm" {...props}>
      <FormSection title={t('form.crmTeam')} icon={<IconBuilding size={18} />}>
        <FormRow cols={2}>
          <Field name="name" label={t('form.name')} />
        </FormRow>
      </FormSection>
      {/* Участники команды. team_crm.update(user_ids) инвалидирует их сессии
          (publish_roles_changed) → пересчёт {{team_ids}} для доступа к чатам. */}
      <FormSection title={t('team_crm.user_ids')} icon={<IconUser size={18} />}>
        <Field name="user_ids" showSelect label={t('team_crm.user_ids')}>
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
  const { t } = useTranslation('leads');
  return (
    <Form<LeadStageRecord> model="lead_stage" {...props}>
      <FormSection title={t('leads.stage_id')} icon={<IconProgress size={18} />}>
        <FormRow cols={2}>
          <Field name="name" label={t('form.name')} />
          <Field name="sequence" label={t('lead_stage.sequence')} />
        </FormRow>

        <FormRow cols={2}>
          {/* Воронка стадии: канбан выбранной воронки показывает только её
              стадии. Без воронки стадия не попадёт ни в одну доску. */}
          <Field name="funnel_id" label={t('leads.funnel_id')} quickCreate required />
        </FormRow>

        <FormRow cols={2}>
          <Field name="progress_auto" label={t('form.leadProgress')} />
          <Field
            name="progress"
            label={t('lead_stage.progress')}
            widget="progress"
            enabledBy="progress_auto"
          />
        </FormRow>
      </FormSection>

      <FormSection title={t('form.settings')} icon={<IconPalette size={18} />}>
        <FormRow cols={2}>
          <Field name="color" label={t('lead_stage.color')} widget="color" />
          <Field name="fold" label={t('form.foldedInKanban')} />
        </FormRow>
        <Field name="active" label={t('lead_funnel.active')} />
      </FormSection>
    </Form>
  );
}

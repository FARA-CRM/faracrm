import { useParams } from 'react-router-dom';
import { useWorkspaceLayout } from '@/components/ModernTheme/ThemeContext';
import { SalesRecordLayout } from './SalesRecordLayout';
import { Form } from '@/components/Form/Form';
import { Field } from '@/components/List/Field';
import { ViewFormProps } from '@/route/type';
import type {
  SaleRecord,
  SaleLineRecord,
  TaxRecord,
  SaleStageRecord,
} from '@/types/records';
import {
  FormSection,
  FormRow,
  FormCol,
  FormTabs,
  FormTab,
} from '@/components/Form/Layout';
import { useAppInstalled } from '@/hooks/useInstalledApps';
import './OrderPaymentsTab';
import { SalesTotalsSummary } from './TotalsSummary';
import {
  IconShoppingCart,
  IconList,
  IconReceipt,
  IconProgress,
  IconPalette,
  IconCurrencyDollar,
  IconPackage,
  IconServicemark,
} from '@tabler/icons-react';
import { FieldContacts } from '@/components/ContactsWidget';
import { CopyRecordButton } from '@/components/Form/CopyRecordButton';
import { useTranslation } from 'react-i18next';

/**
 * Форма заказа на продажу
 */
export function ViewFormSales(props: ViewFormProps) {
  const { t } = useTranslation('sales');
  const { id } = useParams<{ id: string }>();
  const workspaceLayout = useWorkspaceLayout();
  const standaloneOrder = workspaceLayout && !!id && !props.embeddedRecordId && !props.isCreateForm
    && !props.modalClose && !props.parentForm;
  const sectionLayout = standaloneOrder || (workspaceLayout && !!props.embeddedRecordId);
  const paymentsInstalled = useAppInstalled('payment_sales');

  // Кнопка «Печать» — у тулбара формы, отдельно подключать не нужно
  return (
    <Form<SaleRecord> model="sales" {...props} actions={<CopyRecordButton />}
      recordLayout={standaloneOrder ? SalesRecordLayout : undefined}>
      {/* Основная информация */}
      <FormSection
        title={t('form.main')}
        presentation={sectionLayout ? 'details' : undefined}
        preferenceKey="general"
        icon={<IconShoppingCart size={18} />}>
        <FormRow cols={3}>
          <Field name="name" label={t('sales.name')} />
          {/* Воронка — свой набор стадий и свой канбан. Смена воронки на
              бэкенде переводит заказ на первую стадию новой воронки (см.
              funnel_mixin.py); стадии в списке — только этой воронки. */}
          <Field name="funnel_id" label={t('sales.funnel_id')} quickCreate required />
          <Field
            name="stage_id"
            label={t('sales.stage_id')}
            filter={(values: Record<string, any>) => {
              const funnel = values.funnel_id;
              const funnelId =
                typeof funnel === 'object' ? funnel?.id : funnel;
              return funnelId ? [['funnel_id', '=', funnelId]] : [];
            }}
          />
        </FormRow>
        <FormRow cols={2}>
          <Field name="partner_id" label={t('form.customer')} quickCreate />
          <FieldContacts
            name="contact_ids"
            label={t('sales.contact_ids')}
            parentField="partner_id"
            parentModel="partners"
          />
        </FormRow>
        <FormRow cols={2}>
          <Field name="date_order" label={t('sales.date_order')} />
          <Field name="user_id" label={t('sales.user_id')} />
        </FormRow>
        <FormRow cols={2}>
          <Field name="progress" label={t('sales.progress')} widget="progress" />
        </FormRow>
      </FormSection>

      {/* Вкладки */}
      <FormTabs defaultTab="lines" presentation={sectionLayout ? 'sections' : 'tabs'}>
        {paymentsInstalled && (
          <FormTab
            name="payments"
            label={t('payments.title')}
            icon={<IconCurrencyDollar size={16} />}
          />
        )}
        <FormTab
          name="lines"
          label={t('sales.order_line_ids')}
          icon={<IconList size={16} />}>
          {/* Таблица позиций (~75%) слева, блок итогов (~25%) справа.
              FormRow=SimpleGrid(4 кол.), FormCol span 3 / span 1. */}
          <FormRow cols={standaloneOrder ? 1 : 4}>
            <FormCol span={standaloneOrder ? 1 : 3}>
              <Field
                name="order_line_ids"
                label=""
                displayField="product_id"
                showCreate={true}
                showSelect={false}
                customForm={ViewFormSaleLinesPopup}
                inline_create={false}
                inline_update={true}
                quickCreateFields={['product_id']}>
                <Field name="id" label={t('sales.id')} />
                <Field
                  name="product_id"
                  label={t('sale_line.product_id')}
                  quickCreate
                />
                <Field
                  name="product_uom_qty"
                  label={t('sale_line.product_uom_qty')}
                />
                <Field
                  name="product_uom_id"
                  label={t('sale_line.product_uom_id')}
                />
                <Field name="price_unit" label={t('sale_line.price_unit')} />
                <Field name="discount" label={t('sale_line.discount')} />
                <Field name="tax_id" label={t('sale_line.tax_id')} />
                <Field
                  name="price_subtotal"
                  label={t('sale_line.price_subtotal')}
                />
                <Field name="price_total" label={t('sale_line.price_total')} />
              </Field>
            </FormCol>
            <FormCol span={1}>
              {/* children — только для выборки полей с сервера,
                  SalesTotalsSummary их не рендерит (см. utils.tsx). */}
              <SalesTotalsSummary>
                <Field name="amount_undiscounted" />
                <Field name="amount_untaxed" />
                <Field name="amount_tax" />
                <Field name="amount_total" />
                <Field name="amount_paid" />
              </SalesTotalsSummary>
            </FormCol>
          </FormRow>
        </FormTab>

        <FormTab
          name="info"
          label={t('form.details')}
          icon={<IconReceipt size={16} />}>
          <FormSection>
            <FormRow cols={2}>
              <Field name="company_id" label={t('sales.company_id')} />
              <Field name="active" label={t('sales.active')} />
            </FormRow>
            <FormRow cols={2}>
              <Field name="origin" label={t('sales.origin')} />
              {/* <Field name="id" label="ID" /> */}
            </FormRow>
          </FormSection>
        </FormTab>
        <FormTab name="notes" label={t('sales.notes')} icon={<IconReceipt size={16} />}>
          <Field name="notes" label={t('sales.notes')} />
        </FormTab>
      </FormTabs>
    </Form>
  );
}

/**
 * Форма позиции заказа
 */
export function ViewFormSaleLinesPopup(props: ViewFormProps) {
  const { t } = useTranslation('sales');
  return (
    <Form<SaleLineRecord> model="sale_line" {...props}>
      <FormSection
        title={t('sale_line.product_id')}
        icon={<IconPackage size={18} />}>
        <FormRow cols={1}>
          <Field
            name="product_id"
            label={t('sale_line.product_id')}
            quickCreate
          />
        </FormRow>
        <FormRow cols={2}>
          <Field
            name="product_uom_qty"
            label={t('sale_line.product_uom_qty')}
          />
          <Field name="product_uom_id" label={t('sale_line.product_uom_id')} />
        </FormRow>
      </FormSection>

      <FormSection
        title={t('menu.price')}
        icon={<IconCurrencyDollar size={18} />}>
        <FormRow cols={2}>
          <Field name="price_unit" label={t('sale_line.price_unit')} />
          <Field name="discount" label={t('sale_line.discount')} />
        </FormRow>
        <FormRow cols={2}>
          <Field name="tax_id" label={t('sale_line.tax_id')} />
          <Field name="price_tax" label={t('sale_line.price_tax')} />
        </FormRow>
        <FormRow cols={2}>
          <Field name="price_subtotal" label={t('sale_line.price_subtotal')} />
          <Field name="price_total" label={t('sale_line.price_total')} />
        </FormRow>
      </FormSection>

      <FormSection
        title={t('menu.service')}
        icon={<IconServicemark size={18} />}>
        <FormRow cols={1}>
          <Field name="notes" label={t('sale_line.notes')} />
        </FormRow>
        <FormRow cols={2}>
          <Field name="sale_id" label={t('sale_line.sale_id')} />
          <Field name="sequence" label={t('sale_line.sequence')} />
        </FormRow>
      </FormSection>
    </Form>
  );
}
export function ViewFormSaleLines(props: ViewFormProps) {
  const { t } = useTranslation('sales');
  return (
    <Form<SaleLineRecord> model="sale_line" {...props}>
      <FormSection title={t('form.line')} icon={<IconList size={18} />}>
        <FormRow cols={2}>
          <Field name="sale_id" label={t('sale_line.sale_id')} />
          <Field name="sequence" label={t('sale_line.sequence')} />
        </FormRow>
        <FormRow cols={2}>
          <Field
            name="product_id"
            label={t('sale_line.product_id')}
            quickCreate
          />
          <Field name="product_uom_id" label={t('sale_line.product_uom_id')} />
        </FormRow>
      </FormSection>

      <FormSection title={t('form.pricesAndQuantity')} icon={<IconReceipt size={18} />}>
        <FormRow cols={3}>
          <Field
            name="product_uom_qty"
            label={t('sale_line.product_uom_qty')}
          />
          <Field name="price_unit" label={t('sale_line.price_unit')} />
          <Field name="discount" label={t('sale_line.discount')} />
        </FormRow>
        <FormRow cols={3}>
          <Field name="tax_id" label={t('sale_line.tax_id')} />
          <Field name="price_subtotal" label={t('sale_line.price_subtotal')} />
          <Field name="price_total" label={t('sale_line.price_total')} />
        </FormRow>
        <Field name="price_tax" label={t('sale_line.price_tax')} />
      </FormSection>

      <Field name="notes" label={t('sale_line.notes')} />
    </Form>
  );
}

/**
 * Форма налога
 */
export function ViewFormTax(props: ViewFormProps) {
  const { t } = useTranslation('sales');
  return (
    <Form<TaxRecord> model="tax" {...props}>
      <FormSection title={t('sale_line.tax_id')} icon={<IconReceipt size={18} />}>
        <FormRow cols={2}>
          <Field name="id" label="ID" />
          <Field name="name" label={t('form.name')} />
          <Field name="amount" label={t('tax.amount')} />
        </FormRow>
      </FormSection>
    </Form>
  );
}

/**
 * Форма стадии продажи
 */
export function ViewFormSaleStage(props: ViewFormProps) {
  const { t } = useTranslation('sales');
  return (
    <Form<SaleStageRecord> model="sale_stage" {...props}>
      <FormSection title={t('sales.stage_id')} icon={<IconProgress size={18} />}>
        <FormRow cols={2}>
          <Field name="name" label={t('form.name')} />
          <Field name="sequence" label={t('sale_stage.sequence')} />
        </FormRow>

        <FormRow cols={2}>
          {/* Воронка стадии: канбан выбранной воронки показывает только её
              стадии. Без воронки стадия не попадёт ни в одну доску. */}
          <Field name="funnel_id" label={t('sales.funnel_id')} quickCreate required />
        </FormRow>

        <FormRow cols={2}>
          <Field name="progress_auto" label={t('form.orderProgress')} />
          <Field
            name="progress"
            label={t('sale_stage.progress')}
            widget="progress"
            enabledBy="progress_auto"
          />
        </FormRow>
      </FormSection>

      <FormSection title={t('form.settings')} icon={<IconPalette size={18} />}>
        <FormRow cols={2}>
          <Field name="color" label={t('sale_stage.color')} />
          <Field name="fold" label={t('form.foldedInKanban')} />
        </FormRow>
        <Field name="active" label={t('sale_funnel.active')} />
      </FormSection>
    </Form>
  );
}

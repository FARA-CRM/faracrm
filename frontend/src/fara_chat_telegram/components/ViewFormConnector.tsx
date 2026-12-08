import { Button, Text } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useTestConnectorMutation } from '@/services/api/chat';
import { FieldSelection } from '@/components/Form/Fields/FieldSelection';
import { FieldChar } from '@/components/Form/Fields/FieldChar';
import { FormRow, FormSection } from '@/components/Form/Layout';
import { useTranslation } from 'react-i18next';
import { useParams } from 'react-router-dom';
import { useFormContext } from '@/components/Form/FormContext';
import { registerExtension } from '@/shared/extensions';
import { WebhookSection } from '@/fara_chat/components/WebhookSection';

/**
 * Расширение формы коннектора для Telegram.
 * Добавляется в таб "connection".
 */
export function ViewFormConnectorTelegram() {
  const { t } = useTranslation('chat');
  const form = useFormContext();
  const { id } = useParams<{ id: string }>();
  const connectorId = Number(id);
  const hasSavedConnector = Number.isSafeInteger(connectorId) && connectorId > 0;
  const [testConnector, { isLoading }] = useTestConnectorMutation();

  if (form.values?.type !== 'telegram') {
    return null;
  }

  return (
    <FormSection
      title={t('connector.groups.telegram', 'Telegram Bot')}
      collapsible>
      <FormRow cols={1}>
        <FieldSelection name="telegram_receive_mode" label={t('connector.telegram.receiveMode')} />
        <Text size="sm" c="dimmed">{t('connector.telegram.receiveModeHint')}</Text>
        <FieldChar
          name="access_token"
          label={t('connector.fields.telegramBotToken', 'Bot Token')}
          placeholder="123456:ABC-DEF1234ghIkl-zyx57W2v..."
        />
        <FieldChar
          name="external_account_id"
          label={t('connector.fields.telegramBotId')}
        />
        <FieldChar
          name="connector_url"
          label={t('connector.fields.connectorUrl')}
          placeholder="https://api.telegram.org"
        />
        <FieldChar
          name="telegram_proxy_url"
          label={t('connector.telegram.proxyUrl')}
          type="password"
          autoComplete="off"
          placeholder="http://proxy.example:3128"
        />
      </FormRow>
      <Text size="sm" c="dimmed" mb="xs">
        {t('connector.telegram.proxyHint')}
      </Text>
      <Button
        variant="light"
        loading={isLoading}
        disabled={!hasSavedConnector}
        onClick={async () => {
          try {
            const response = await testConnector({
              connectorId,
            }).unwrap();
            notifications.show({
              message: t(
                response.data.ok
                  ? 'connector.telegram.connectionOk'
                  : 'connector.telegram.connectionFailed',
              ),
              color: response.data.ok ? 'green' : 'red',
            });
          } catch {
            notifications.show({
              message: t('connector.telegram.connectionFailed'),
              color: 'red',
            });
          }
        }}>
        {t('connector.telegram.testConnection')}
      </Button>
      <Text size="sm" c="dimmed" mt="xs">
        {t(hasSavedConnector ? 'connector.telegram.checkSaved' : 'connector.telegram.saveBeforeCheck')}
      </Text>
    </FormSection>
  );
}

/**
 * Webhook секция для Telegram.
 * Использует общий компонент WebhookSection.
 */
export function ViewFormConnectorTelegramWebhooks() {
  const { t } = useTranslation('chat');
  const form = useFormContext();

  if (form.values?.type !== 'telegram') {
    return null;
  }

  if (form.values.telegram_receive_mode === 'external_polling') {
    return <Text c="dimmed">{t('connector.telegram.externalPollingHint')}</Text>;
  }
  return <WebhookSection sourceName="Telegram" showConnectorUrl={false} />;
}

/**
 * Пустой компонент для замены таба auth у Telegram.
 */
export function ViewFormConnectorTelegramEmptyAuth() {
  const { t } = useTranslation('chat');
  const form = useFormContext();

  if (form.values?.type !== 'telegram') {
    return null;
  }

  return (
    <FormSection>
      <p style={{ color: 'var(--mantine-color-dimmed)' }}>
        {t(
          'connector.telegram.noAuthRequired',
          'Telegram использует Bot Token для авторизации. Настройте его во вкладке "Подключение".',
        )}
      </p>
    </FormSection>
  );
}

// Регистрируем расширения
registerExtension(
  'chat_connector',
  ViewFormConnectorTelegram,
  'after:FormTab:connection',
  ['access_token', 'external_account_id', 'telegram_proxy_url', 'connector_url', 'telegram_receive_mode'],
);

registerExtension(
  'chat_connector',
  ViewFormConnectorTelegramWebhooks,
  'after:FormTab:webhooks',
  ['webhook_url', 'webhook_state', 'webhook_hash', 'telegram_receive_mode'],
);

registerExtension(
  'chat_connector',
  ViewFormConnectorTelegramEmptyAuth,
  'after:FormTab:auth',
);

export default ViewFormConnectorTelegram;

import { Button } from '@mantine/core';
import { IconMessage } from '@tabler/icons-react';
import { Link, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useHasWorkspaceApp } from '@/hooks/useWorkspaceApps';
import { useResolveRecordPartnerChatQuery } from '@/services/api/chat';

export function OpenLeadChatButton() {
  const { t } = useTranslation('leads');
  const { id } = useParams();
  const resId = Number(id);
  const canUseChat = useHasWorkspaceApp()('communication');
  const { currentData } = useResolveRecordPartnerChatQuery(
    { resModel: 'leads', resId },
    { skip: !canUseChat || !Number.isSafeInteger(resId) || resId <= 0 },
  );
  if (!canUseChat || !currentData?.chat_id) return null;

  return (
    <Button component={Link} to={`/chat?open=${currentData.chat_id}`} variant="default"
      leftSection={<IconMessage size={16} />}>
      {t('openCustomerChat')}
    </Button>
  );
}

import { Button, Menu, ScrollArea } from '@mantine/core';
import { IconChevronDown } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useSearchQuery } from '@/services/api/crudApi';
import type { Chat } from '@/services/api/chat';

export function ChatLeadsMenu({ chat }: { chat: Chat }) {
  const { t } = useTranslation('chat');
  const partners = [...new Map(
    chat.members
      ?.filter(member => member.member_type === 'partner' && member.is_active !== false)
      .map(({ id, name }) => [id, { id, name }] as const) ?? [],
  ).values()];
  const partnerIds = partners.map(partner => partner.id);
  const eligible = !chat.is_internal && chat.chat_type === 'group' && partnerIds.length > 0;
  const { currentData, isError } = useSearchQuery({
    model: 'leads',
    fields: ['id', 'name'],
    filter: [['partner_id', 'in', partnerIds], ['active', '=', true]],
    sort: 'id',
    order: 'desc',
    limit: 20,
  }, { skip: !eligible });

  if (!eligible || !currentData && !isError) return null;

  const leads = currentData?.data ?? [];
  const canCreate = !isError && leads.length === 0;
  if (canCreate && partners.length === 1) {
    return (
      <Button component={Link} to="/leads/create" state={{ leadPartner: partners[0] }}
        size="xs" variant="default">
        {t('createCustomerLead')}
      </Button>
    );
  }
  if (!isError && leads.length === 1) {
    return (
      <Button component={Link} to={`/leads/${leads[0].id}`} size="xs" variant="default">
        {t('openCustomerLead')}
      </Button>
    );
  }

  return (
    <Menu position="bottom-end" floatingStrategy="fixed">
      <Menu.Target>
        <Button size="xs" variant="default" rightSection={<IconChevronDown size={14} />}>
          {t(canCreate ? 'createCustomerLead' : 'customerLeads')}
        </Button>
      </Menu.Target>
      <Menu.Dropdown maw="min(320px, calc(100vw - 24px))">
        {isError ? <Menu.Label>{t('customerLeadsUnavailable')}</Menu.Label>
          : canCreate ? partners.map(partner => (
              <Menu.Item key={partner.id} component={Link} to="/leads/create"
                state={{ leadPartner: partner }}>
                {partner.name}
              </Menu.Item>
            ))
          : <ScrollArea.Autosize mah={280}>
              {leads.map(lead => (
                <Menu.Item key={lead.id} component={Link} to={`/leads/${lead.id}`}>
                  {String(lead.name)}
                </Menu.Item>
              ))}
            </ScrollArea.Autosize>}
      </Menu.Dropdown>
    </Menu>
  );
}

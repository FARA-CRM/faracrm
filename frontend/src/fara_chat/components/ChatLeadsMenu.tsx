import { Menu, ScrollArea } from '@mantine/core';
import { IconBriefcase, IconPlus } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useSearchQuery } from '@/services/api/crudApi';
import type { Chat } from '@/services/api/chat';

export function ChatLeadsMenu({ chat }: { chat: Chat }) {
  const { t } = useTranslation('chat');
  const partners = [
    ...new Map(
      chat.members
        ?.filter(
          member =>
            member.member_type === 'partner' && member.is_active !== false,
        )
        .map(({ id, name }) => [id, { id, name }] as const) ?? [],
    ).values(),
  ];
  const partnerIds = partners.map(partner => partner.id);
  const eligible =
    !chat.is_internal && chat.chat_type === 'group' && partnerIds.length > 0;
  const { currentData, isError } = useSearchQuery(
    {
      model: 'leads',
      fields: ['id', 'name'],
      filter: [
        ['partner_id', 'in', partnerIds],
        ['active', '=', true],
      ],
      sort: 'id',
      order: 'desc',
      limit: 20,
    },
    { skip: !eligible },
  );

  if (!eligible || (!currentData && !isError)) return null;

  const leads = currentData?.data ?? [];
  const canCreate = !isError && leads.length === 0;

  if (canCreate && partners.length === 1) {
    return (
      <>
        <Menu.Item
          leftSection={<IconPlus size={16} />}
          component={Link}
          to="/leads/create"
          state={{ leadPartner: partners[0] }}>
          {t('createCustomerLead')}
        </Menu.Item>
        <Menu.Divider />
      </>
    );
  }

  if (!isError && leads.length === 1) {
    return (
      <>
        <Menu.Item
          leftSection={<IconBriefcase size={16} />}
          component={Link}
          to={`/leads/${leads[0].id}`}>
          {t('openCustomerLead')}
        </Menu.Item>
        <Menu.Divider />
      </>
    );
  }

  return (
    <>
      <Menu.Label>
        {t(canCreate ? 'createCustomerLead' : 'customerLeads')}
      </Menu.Label>
      {isError ? (
        <Menu.Item disabled>{t('customerLeadsUnavailable')}</Menu.Item>
      ) : canCreate ? (
        partners.map(partner => (
          <Menu.Item
            key={partner.id}
            leftSection={<IconPlus size={16} />}
            component={Link}
            to="/leads/create"
            state={{ leadPartner: partner }}>
            {partner.name}
          </Menu.Item>
        ))
      ) : (
        <ScrollArea.Autosize mah={240}>
          {leads.map(lead => (
            <Menu.Item
              key={lead.id}
              leftSection={<IconBriefcase size={16} />}
              component={Link}
              to={`/leads/${lead.id}`}>
              {String(lead.name)}
            </Menu.Item>
          ))}
        </ScrollArea.Autosize>
      )}
      <Menu.Divider />
    </>
  );
}

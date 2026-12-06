import { useState } from 'react';
import { Button, Menu, ScrollArea } from '@mantine/core';
import { IconChevronDown } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useSearchQuery } from '@/services/api/crudApi';
import type { Chat } from '@/services/api/chat';

export function ChatLeadsMenu({ chat }: { chat: Chat }) {
  const { t } = useTranslation('chat');
  const [opened, setOpened] = useState(false);
  const partnerIds = [...new Set(chat.members
    ?.filter(member => member.member_type === 'partner' && member.is_active !== false)
    .map(member => member.id) ?? [])];
  const eligible = !chat.is_internal && chat.chat_type === 'group' && partnerIds.length > 0;
  const { currentData, isFetching, isError } = useSearchQuery({
    model: 'leads',
    fields: ['id', 'name'],
    filter: [['partner_id', 'in', partnerIds], ['active', '=', true]],
    sort: 'id',
    order: 'desc',
    limit: 20,
  }, { skip: !eligible || !opened });

  if (!eligible) return null;

  return (
    <Menu opened={opened} onChange={setOpened} position="bottom-end" floatingStrategy="fixed">
      <Menu.Target>
        <Button size="xs" variant="default" rightSection={<IconChevronDown size={14} />}>
          {t('customerLeads')}
        </Button>
      </Menu.Target>
      <Menu.Dropdown maw="min(320px, calc(100vw - 24px))">
        {isError ? <Menu.Label>{t('customerLeadsUnavailable')}</Menu.Label>
          : isFetching ? <Menu.Label>{t('customerLeadsLoading')}</Menu.Label>
          : !currentData?.data?.length ? <Menu.Label>{t('customerLeadsEmpty')}</Menu.Label>
          : <ScrollArea.Autosize mah={280}>
              {currentData.data.map(lead => (
                <Menu.Item key={lead.id} component={Link} to={`/leads/${lead.id}`}>
                  {String(lead.name)}
                </Menu.Item>
              ))}
            </ScrollArea.Autosize>}
      </Menu.Dropdown>
    </Menu>
  );
}

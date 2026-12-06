import { useState } from 'react';
import {
  Alert, Badge, Button, CopyButton, Group, Loader, Modal, MultiSelect,
  NumberInput, Paper, PasswordInput, Select, Stack, Table, Tabs, Text, TextInput, Title,
} from '@mantine/core';
import { useForm } from '@mantine/form';
import { useDebouncedValue } from '@mantine/hooks';
import { IconKey, IconPlus } from '@tabler/icons-react';
import { useSelector } from 'react-redux';
import { useTranslation } from 'react-i18next';
import { selectCurrentSession } from '@/slices/authSlice';
import { useSearchQuery } from '@/services/api/crudApi';
import type { FilterExpression } from '@/services/api/crudTypes';
import {
  issueMcpToken, useMcpTokensQuery, useMcpToolsQuery, useRevokeMcpTokenMutation,
  type McpToken, type McpTool,
} from './api';

function Tokens({ adminToken }: { adminToken: string }) {
  const { t, i18n } = useTranslation('mcp');
  const [cursors, setCursors] = useState([0]);
  const [dialog, setDialog] = useState<'issue' | 'secret' | null>(null);
  const [secret, setSecret] = useState('');
  const [issuing, setIssuing] = useState(false);
  const [issueError, setIssueError] = useState(false);
  const [revoking, setRevoking] = useState<McpToken | null>(null);
  const [revokeError, setRevokeError] = useState(false);
  const [selectedApps, setSelectedApps] = useState<string[]>([]);
  const [search, setSearch] = useState('');
  const [selectedOwner, setSelectedOwner] = useState<{ value: string; label: string }>();
  const [ownerQuery] = useDebouncedValue(search.trim(), 250);
  const tools = useMcpToolsQuery();
  const appGroups = new Map<string, { name: string; tools: McpTool[] }>();
  for (const tool of tools.data ?? []) {
    const group = appGroups.get(tool.app_code);
    if (group) group.tools.push(tool);
    else appGroups.set(tool.app_code, { name: tool.app_name, tools: [tool] });
  }
  const groups = [...appGroups.entries()];
  const allToolNames = (tools.data ?? []).map(tool => tool.name);
  const tokens = useMcpTokensQuery(cursors[cursors.length - 1], { skip: !tools.isSuccess });
  const [revoke, revokeState] = useRevokeMcpTokenMutation();
  const filter: FilterExpression = [['active', '=', true], ['is_admin', '=', false]];
  if (ownerQuery) filter.push(['name', 'ilike', ownerQuery]);
  const owners = useSearchQuery(
    { model: 'users', fields: ['id', 'name'], filter, limit: 30, sort: 'name', order: 'asc' },
    { skip: dialog !== 'issue' },
  );
  const ownerOptions = (owners.currentData?.data ?? []).map(owner => ({
    value: String(owner.id),
    label: `${owner.name} (#${owner.id})`,
  }));
  if (selectedOwner && !ownerOptions.some(owner => owner.value === selectedOwner.value)) {
    ownerOptions.push(selectedOwner);
  }
  const form = useForm({
    initialValues: { label: '', userId: '', tools: [] as string[], ttl: '' as number | string },
    validate: {
      label: value => (value.trim() ? null : t('required')),
      userId: value => (value ? null : t('required')),
      tools: value => (value.length ? null : t('required')),
      ttl: value => (value === '' || (typeof value === 'number' && Number.isInteger(value) &&
        value >= 1 && value <= 365) ? null : t('ttlError')),
    },
  });
  const formatDate = (value: string | null) =>
    value ? new Date(value).toLocaleString(i18n.language) : '—';

  const selectApps = (codes: string[]) => {
    setSelectedApps(codes);
    const names = groups.flatMap(([code, group]) =>
      codes.includes(code) ? group.tools.map(tool => tool.name) : [],
    );
    form.setFieldValue('tools', [...new Set(names)]);
  };

  const selectAllTools = () => {
    setSelectedApps([]);
    form.setFieldValue('tools', allToolNames);
  };

  const openIssue = (appCode?: string) => {
    form.reset();
    if (appCode) selectApps([appCode]);
    else selectAllTools();
    setSearch('');
    setSelectedOwner(undefined);
    setIssueError(false);
    setDialog('issue');
  };

  const closeDialog = () => {
    if (issuing) return;
    setSecret('');
    setDialog(null);
  };

  const issue = form.onSubmit(async values => {
    if (issuing) return;
    setIssuing(true);
    setIssueError(false);
    try {
      const result = await issueMcpToken(adminToken, {
        label: values.label.trim(),
        user_id: Number(values.userId),
        tools: values.tools,
        ttl_days: values.ttl === '' ? null : Number(values.ttl),
      });
      setSecret(result.token);
      setDialog('secret');
      void tokens.refetch();
    } catch {
      setIssueError(true);
    } finally {
      setIssuing(false);
    }
  });

  async function confirmRevoke() {
    if (!revoking || revokeState.isLoading) return;
    setRevokeError(false);
    try {
      await revoke(revoking.id).unwrap();
      setRevoking(null);
    } catch {
      setRevokeError(true);
    }
  }

  return (
    <Stack p="md" maw={1280} mx="auto" gap="lg">
      <Group justify="space-between" align="flex-start">
        <Stack gap={4}>
          <Text size="sm" c="dimmed">MCP</Text>
          <Title order={2}>{t('title')}</Title>
          <Text c="dimmed" size="sm">{t('description')}</Text>
        </Stack>
        <Button
          leftSection={<IconPlus size={18} />}
          disabled={!tools.data?.length || !tokens.isSuccess}
          onClick={() => openIssue()}>
          {t('issue')}
        </Button>
      </Group>
      <Tabs defaultValue="tokens" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="tokens">{t('title')}</Tabs.Tab>
          <Tabs.Tab value="tools">{t('toolsCatalog')}</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="tools" pt="md">
        <Stack>
          {tools.isError ? <Alert color="red">{t('loadError')}</Alert>
            : tools.isLoading ? <Loader size="sm" />
            : groups.length === 0 ? <Text c="dimmed">{t('noTools')}</Text>
            : groups.map(([code, group]) => (
              <Paper key={code} withBorder p="md">
                <Stack>
                  <Group justify="space-between">
                    <div>
                      <Title order={3}>{group.name}</Title>
                      <Text size="sm" c="dimmed">{code}</Text>
                    </div>
                    <Button variant="light" onClick={() => openIssue(code)}>
                      {t('issueForApp')}
                    </Button>
                  </Group>
                  {group.tools.map(tool => (
                    <Stack key={tool.name} gap={4}>
                      <Group gap="xs">
                        <Text ff="monospace" fw={500} style={{ overflowWrap: 'anywhere' }}>{tool.name}</Text>
                        {tool.annotations.readOnlyHint && <Badge variant="light">{t('readOnly')}</Badge>}
                      </Group>
                      <Text size="sm" c="dimmed">{tool.description}</Text>
                    </Stack>
                  ))}
                </Stack>
              </Paper>
            ))}
        </Stack>
        </Tabs.Panel>
        <Tabs.Panel value="tokens" pt="md">
      {tools.isError || tokens.isError ? (
        <Alert color="red">{t('loadError')}</Alert>
      ) : tools.isLoading || tokens.isFetching ? (
        <Loader size="sm" />
      ) : !tokens.data?.length ? (
        <Paper withBorder p="lg"><Text c="dimmed">{t('empty')}</Text></Paper>
      ) : (
        <Paper withBorder>
          <Table.ScrollContainer minWidth={720}>
            <Table verticalSpacing="sm" highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  {['label', 'owner', 'tools', 'status', 'expires', 'lastUsed', 'actions'].map(key =>
                    <Table.Th key={key}>{t(key)}</Table.Th>,
                  )}
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {tokens.data.map(token => {
                  const active = !token.revoked_at && (token.expires_at === null || Date.parse(token.expires_at) > Date.now());
                  return (
                    <Table.Tr key={token.id}>
                      <Table.Td fw={500}>{token.label}</Table.Td>
                      <Table.Td>#{token.user_id}</Table.Td>
                      <Table.Td><Group gap={4}>
                        {token.tools.map(tool => <Badge key={tool} variant="light">{tool}</Badge>)}
                      </Group></Table.Td>
                      <Table.Td><Badge color={active ? 'green' : 'gray'}>
                        {t(token.revoked_at ? 'revoked' : active ? 'active' : 'expired')}
                      </Badge></Table.Td>
                      <Table.Td>{token.expires_at === null ? t('noExpiry') : formatDate(token.expires_at)}</Table.Td>
                      <Table.Td>{formatDate(token.last_used_at)}</Table.Td>
                      <Table.Td>{active && (
                        <Button variant="subtle" color="red" size="compact-sm" onClick={() => {
                          setRevokeError(false);
                          setRevoking(token);
                        }}>{t('revoke')}</Button>
                      )}</Table.Td>
                    </Table.Tr>
                  );
                })}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </Paper>
      )}
      {(cursors.length > 1 || tokens.data?.length === 100) && (
        <Group justify="flex-end">
          <Button variant="default" disabled={cursors.length === 1 || tokens.isFetching}
            onClick={() => setCursors(cursors.slice(0, -1))}>{t('previous')}</Button>
          <Button variant="default" disabled={tokens.data?.length !== 100 || tokens.isFetching}
            onClick={() => {
              const last = tokens.data?.[99];
              if (last) setCursors([...cursors, last.id]);
            }}>{t('next')}</Button>
        </Group>
      )}
        </Tabs.Panel>
      </Tabs>
      <Modal opened={dialog === 'issue'} onClose={closeDialog} title={t('issue')}
        closeOnEscape={!issuing} closeOnClickOutside={!issuing} withCloseButton={!issuing}>
        <form onSubmit={issue}>
          <Stack>
            {issueError && <Alert color="red">{t('issueError')}</Alert>}
            <TextInput label={t('label')} withAsterisk maxLength={100} {...form.getInputProps('label')} />
            <Select searchable label={t('owner')} withAsterisk data={ownerOptions}
              searchValue={search} onSearchChange={setSearch}
              filter={({ options }) => options}
              nothingFoundMessage={owners.isError ? t('loadError') : owners.isFetching ? t('loading') : t('noUsers')}
              value={form.values.userId || null} error={form.errors.userId}
              onChange={(value, option) => {
                form.setFieldValue('userId', value ?? '');
                setSelectedOwner(value ? { value, label: option.label } : undefined);
              }} />
            <MultiSelect label={t('applications')} description={t('applicationsHint')} searchable clearable
              data={groups.map(([code, group]) => ({ value: code, label: group.name }))}
              value={selectedApps} onChange={selectApps} />
            <Button type="button" variant="subtle" size="compact-sm" style={{ alignSelf: 'flex-start' }}
              onClick={selectAllTools}>
              {t('allTools')}
            </Button>
            <MultiSelect label={t('tools')} withAsterisk searchable
              data={groups.map(([, group]) => ({ group: group.name, items: group.tools.map(tool => tool.name) }))}
              {...form.getInputProps('tools')} />
            <NumberInput label={t('ttl')} placeholder={t('noExpiry')} description={t('ttlHint')}
              min={1} max={365} allowDecimal={false}
              {...form.getInputProps('ttl')} />
            <Group justify="flex-end">
              <Button variant="default" onClick={closeDialog} disabled={issuing}>{t('cancel')}</Button>
              <Button type="submit" loading={issuing}>{t('issue')}</Button>
            </Group>
          </Stack>
        </form>
      </Modal>
      <Modal opened={dialog === 'secret'} title={t('secretTitle')} onClose={closeDialog}>
        <Stack>
          <Alert color="yellow" icon={<IconKey size={18} />}>{t('secretHint')}</Alert>
          <PasswordInput readOnly value={secret} label={t('secret')} autoComplete="off" />
          <Group justify="flex-end">
            <Button variant="default" onClick={closeDialog}>{t('close')}</Button>
            <CopyButton value={secret}>
              {({ copied, copy }) => <Button onClick={copy}>{t(copied ? 'copied' : 'copy')}</Button>}
            </CopyButton>
          </Group>
        </Stack>
      </Modal>
      <Modal opened={!!revoking} title={t('revoke')} onClose={() => {
        if (!revokeState.isLoading) setRevoking(null);
      }}>
        <Stack>
          <Text>{t('revokeConfirm', { label: revoking?.label })}</Text>
          {revokeError && <Alert color="red">{t('revokeError')}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" disabled={revokeState.isLoading} onClick={() => setRevoking(null)}>
              {t('cancel')}
            </Button>
            <Button color="red" loading={revokeState.isLoading} onClick={confirmRevoke}>{t('revoke')}</Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}

export default function TokensPage() {
  const session = useSelector(selectCurrentSession);
  const { t } = useTranslation('mcp');
  return session?.user_id.is_admin && session.token ? (
    <Tokens key={session.token} adminToken={session.token} />
  ) : (
    <Alert m="md" color="red">{t('denied')}</Alert>
  );
}

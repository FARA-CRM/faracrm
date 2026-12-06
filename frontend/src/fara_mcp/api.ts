import { API_BASE_URL } from '@/services/baseQueryWithReauth';
import { crudApi } from '@/services/api/crudApi';

export interface McpTool {
  name: string;
  description: string;
  app_code: string;
  app_name: string;
  annotations: { readOnlyHint: boolean };
}

export interface McpToken {
  id: number;
  label: string;
  user_id: number;
  tools: string[];
  expires_at: string | null;
  revoked_at: string | null;
  last_used_at: string | null;
}

export interface IssueTokenInput {
  label: string;
  user_id: number;
  tools: string[];
  ttl_days: number | null;
}

const mcpApi = crudApi.injectEndpoints({
  endpoints: build => ({
    mcpTools: build.query<McpTool[], void>({
      query: () => '/mcp-admin/tools',
      extraOptions: { silent: true },
    }),
    mcpTokens: build.query<McpToken[], number>({
      query: after_id => ({ url: '/mcp-admin/tokens', params: { after_id } }),
      providesTags: ['McpTokens'],
      extraOptions: { silent: true },
    }),
    revokeMcpToken: build.mutation<void, number>({
      query: id => ({ url: `/mcp-admin/tokens/${id}`, method: 'DELETE' }),
      invalidatesTags: (_result, error) => (error ? [] : ['McpTokens']),
      extraOptions: { silent: true },
    }),
  }),
});

// Keep the returned secret out of RTK Query, the Redux action log and storage.
export async function issueMcpToken(
  adminToken: string,
  input: IssueTokenInput,
): Promise<{ token: string }> {
  const response = await fetch(`${API_BASE_URL}/mcp-admin/tokens`, {
    method: 'POST',
    credentials: 'include',
    cache: 'no-store',
    headers: {
      Authorization: `Bearer ${adminToken}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(input),
  });
  if (!response.ok) throw new Error('MCP token issuance failed');
  return response.json();
}

export const { useMcpToolsQuery, useMcpTokensQuery, useRevokeMcpTokenMutation } =
  mcpApi;

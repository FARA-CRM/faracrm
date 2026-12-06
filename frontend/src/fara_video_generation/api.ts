import { crudApi } from '@/services/api/crudApi';

export type VideoProvider = 'minimax' | 'kling';
type BalanceItem = {
  key?: string;
  label?: string;
  period?: string;
  remaining: number;
  total?: number;
  unit?: string;
};
type Balance = { configured: boolean; rehearsal: boolean; items: BalanceItem[] };
type Configuration = { configured: boolean; rehearsal: boolean };
type Credentials = { api_key: string } | { access_key: string; secret_key: string };
const api = crudApi.injectEndpoints({
  endpoints: build => ({
    videoBalance: build.query<Balance, VideoProvider>({
      query: provider => `/video/${provider}/balance`,
      providesTags: (_result, _error, provider) => [{ type: 'video_generation', id: `balance:${provider}` }],
    }),
    videoConfiguration: build.query<Configuration, VideoProvider>({
      query: provider => `/video/${provider}/configuration`,
    }),
    setVideoConfiguration: build.mutation<Configuration, { provider: VideoProvider; credentials: Credentials }>({
      invalidatesTags: (_result, _error, { provider }) => [{ type: 'video_generation', id: `balance:${provider}` }],
      query: ({ provider, credentials }) => ({
        url: `/video/${provider}/configuration`,
        method: 'PUT',
        body: credentials,
      }),
    }),
    checkVideoProvider: build.mutation<{ ok: boolean }, VideoProvider>({
      query: provider => ({ url: `/video/${provider}/check`, method: 'POST' }),
    }),
  }),
});

export const {
  useVideoBalanceQuery,
  useVideoConfigurationQuery,
  useSetVideoConfigurationMutation,
  useCheckVideoProviderMutation,
} = api;

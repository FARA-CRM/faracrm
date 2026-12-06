import { crudApi } from '@/services/api/crudApi';

export type VideoProvider = 'minimax' | 'kling';
type Configuration = { configured: boolean; rehearsal: boolean };
type Credentials = { api_key: string } | { access_key: string; secret_key: string };
type GenerationRequest = { request_id: string; prompt: string; frame_base64?: string };

const api = crudApi.injectEndpoints({
  endpoints: build => ({
    videoConfiguration: build.query<Configuration, VideoProvider>({
      query: provider => `/video/${provider}/configuration`,
    }),
    setVideoConfiguration: build.mutation<Configuration, { provider: VideoProvider; credentials: Credentials }>({
      query: ({ provider, credentials }) => ({
        url: `/video/${provider}/configuration`,
        method: 'PUT',
        body: credentials,
      }),
    }),
    checkVideoProvider: build.mutation<{ ok: boolean }, VideoProvider>({
      query: provider => ({ url: `/video/${provider}/check`, method: 'POST' }),
    }),
    startVideoGeneration: build.mutation<{ id: number; status: string }, {
      provider: VideoProvider; body: GenerationRequest;
    }>({
      query: ({ provider, body }) => ({ url: `/video/${provider}/generations`, method: 'POST', body }),
      invalidatesTags: [{ type: 'video_generation', id: 'LIST' }],
    }),
  }),
});

export const {
  useVideoConfigurationQuery,
  useSetVideoConfigurationMutation,
  useCheckVideoProviderMutation,
  useStartVideoGenerationMutation,
} = api;

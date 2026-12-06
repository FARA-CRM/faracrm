import { crudApi } from '@/services/api/crudApi';

export type VideoProvider = 'minimax' | 'kling';
type Configuration = { configured: boolean; rehearsal: boolean };
type Credentials = { api_key: string } | { access_key: string; secret_key: string };
export type VideoScalar = string | number | boolean;
export type VideoParameter = {
  key: string;
  default: VideoScalar;
  choices: VideoScalar[];
  inputs: string[];
};
export type VideoModel = {
  id: string;
  label: string;
  inputs: string[];
  parameters: VideoParameter[];
};
type Catalog = {
  rehearsal: boolean;
  connectors: {
    id: string;
    label: string;
    configured: boolean;
    settings_path: string;
    models: VideoModel[];
  }[];
};
type GenerationRequest = {
  provider: string;
  model: string;
  options: Record<string, VideoScalar>;
  request_id: string;
  prompt: string;
  frame_base64?: string;
};

const api = crudApi.injectEndpoints({
  endpoints: build => ({
    videoCatalog: build.query<Catalog, void>({
      query: () => '/neurocreator/catalog',
    }),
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
    startVideoGeneration: build.mutation<{ id: number; status: string }, GenerationRequest>({
      query: body => ({ url: '/neurocreator/generations', method: 'POST', body }),
      invalidatesTags: [{ type: 'video_generation', id: 'LIST' }],
    }),
  }),
});

export const {
  useVideoConfigurationQuery,
  useVideoCatalogQuery,
  useSetVideoConfigurationMutation,
  useCheckVideoProviderMutation,
  useStartVideoGenerationMutation,
} = api;

import { crudApi } from './crudApi';

type BotType = 'telegram' | 'max_bot' | 'max_business';

export interface BotConnector {
  id: number;
  name: string;
  type: BotType;
  active: boolean;
  webhook_state?: string;
  telegram_receive_mode?: 'webhook' | 'external_polling';
  external_account_id?: string;
}

interface BotProfile {
  status: 'connected' | 'disabled' | 'unavailable';
  account_id?: string;
  name?: string;
  username?: string;
  description?: string;
  avatar_url?: string;
}

interface BotActivity {
  incoming: number;
  outgoing: number;
  failed: number;
  dialogs: number;
  last_message_at?: string;
  errors: {
    id: number;
    chat_id: number;
    chat_name: string;
    create_datetime: string;
  }[];
}

const botApi = crudApi.injectEndpoints({
  endpoints: build => ({
    listChatBots: build.query<{ data: BotConnector[] }, void>({
      query: () => '/chat-bots',
    }),
    getBotContacts: build.query<
      { data: { id: number; name: string; chat_id: number }[]; has_next: boolean },
      { id: number; offset: number }
    >({
      query: ({ id, offset }) => ({
        url: `/chat-bots/${id}/contacts`,
        params: { offset },
      }),
    }),
    getBotActivity: build.query<{ data: BotActivity }, number>({
      query: id => `/chat-bots/${id}/activity`,
    }),
    checkBotProfile: build.mutation<{ data: BotProfile }, number>({
      query: id => ({ url: `/chat-bots/${id}/profile/check`, method: 'POST' }),
    }),
    changeBotDescription: build.mutation<void, { id: number; description: string }>({
      query: ({ id, description }) => ({
        url: `/chat-bots/${id}/profile/description`,
        method: 'PUT',
        body: { description },
      }),
    }),
    changeBotAvatar: build.mutation<void, { id: number; photo: File }>({
      query: ({ id, photo }) => ({
        url: `/chat-bots/${id}/profile/avatar`,
        method: 'PUT',
        headers: { 'Content-Type': 'image/jpeg' },
        body: photo,
      }),
    }),
  }),
});

export const {
  useListChatBotsQuery,
  useGetBotActivityQuery,
  useGetBotContactsQuery,
  useCheckBotProfileMutation,
  useChangeBotDescriptionMutation,
  useChangeBotAvatarMutation,
} = botApi;

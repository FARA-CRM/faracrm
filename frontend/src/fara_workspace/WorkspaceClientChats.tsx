import { useState } from 'react';
import { useSelector } from 'react-redux';
import { ChatPage } from '@/fara_chat/components/ChatPage';
import { EmbeddedChatFilter, type ChatFilter } from '@/fara_chat/hooks/useChatFilter';
import type { Chat } from '@/services/api/chat';
import { selectCurrentSession } from '@/slices/authSlice';
import styles from './Workspace.module.css';

export function WorkspaceClientChats({ onChatChange, canSwitchChat }: {
  onChatChange: (chat: Chat | null) => void;
  canSwitchChat: () => boolean;
}) {
  const session = useSelector(selectCurrentSession);
  const [filters, setFilters] = useState<Partial<ChatFilter>>({});
  if (!session?.token || !session.user_id?.id) return null;

  return (
    <EmbeddedChatFilter.Provider value={{
      filter: { ...filters, section: 'clients' },
      update: patch => setFilters(current => ({ ...current, ...patch })),
    }}>
      <div className={styles.clientChats}>
        <ChatPage embedded token={session.token} currentUserId={session.user_id.id}
          currentUserName={session.user_id.name} onChatChange={onChatChange} canSwitchChat={canSwitchChat} />
      </div>
    </EmbeddedChatFilter.Provider>
  );
}

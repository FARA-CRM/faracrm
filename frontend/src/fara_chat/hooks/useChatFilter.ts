import { useNavigate, useSearchParams } from 'react-router-dom';
import { useSyncExternalStore } from 'react';
import { useSelector } from 'react-redux';
import { selectCurrentSession } from '@/slices/authSlice';
import type { ChatSection } from '@/services/api/chat';
import { SECTION_META } from '../sections';

const DEFAULT_SECTIONS = Object.keys(SECTION_META) as ChatSection[];
const ORDER_CHANGED = 'fara-chat-section-order-changed';

function subscribeToSectionOrder(listener: () => void) {
  window.addEventListener(ORDER_CHANGED, listener);
  window.addEventListener('storage', listener);
  return () => {
    window.removeEventListener(ORDER_CHANGED, listener);
    window.removeEventListener('storage', listener);
  };
}

function readSectionOrder(value: string | null): ChatSection[] {
  try {
    const saved: unknown = value ? JSON.parse(value) : null;
    if (Array.isArray(saved)) {
      return [...new Set([...saved.filter(section => DEFAULT_SECTIONS.includes(section)), ...DEFAULT_SECTIONS])];
    }
  } catch {
    // Invalid local preferences fall back to the standard order.
  }
  return DEFAULT_SECTIONS;
}

/**
 * Фильтр списка чатов живёт в URL (/chat?section=clients&scope=team&unread=1):
 * квадраты сайдбара и чипы над списком меняют параметры, список их читает.
 * Без параметров — первый раздел в настройках; своя папка (folder_id) — вместо раздела.
 */
export interface ChatFilter {
  section?: ChatSection;
  folder_id?: number;
  chat_type?: 'direct' | 'group';
  scope?: 'mine' | 'team';
  connector_id?: number;
  unread?: true;
}

function parseSection(params: URLSearchParams, defaultSection: ChatSection): ChatSection | undefined {
  if (params.has('folder_id')) return undefined;
  const section = params.get('section');
  if (section) return section as ChatSection;
  // Чат из уведомления (?open=id): его раздел ещё не известен — ищем по
  // всем, ChatPage после открытия переключит на раздел чата.
  return params.has('open') ? undefined : defaultSection;
}

export function useChatFilter() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const userId = useSelector(selectCurrentSession)?.user_id?.id;
  const orderKey = `fara-chat-section-order:${userId ?? 'anonymous'}`;
  const orderValue = useSyncExternalStore(
    subscribeToSectionOrder,
    () => window.localStorage.getItem(orderKey),
  );
  const sectionOrder = readSectionOrder(orderValue);
  const setSectionOrder = (order: ChatSection[]) => {
    window.localStorage.setItem(orderKey, JSON.stringify(order));
    window.dispatchEvent(new Event(ORDER_CHANGED));
  };


  const folderId = params.get('folder_id');
  const connectorId = params.get('connector_id');
  const filter: ChatFilter = {
    section: parseSection(params, sectionOrder[0]),
    folder_id: folderId ? Number(folderId) : undefined,
    chat_type:
      (params.get('chat_type') as ChatFilter['chat_type']) || undefined,
    scope: (params.get('scope') as ChatFilter['scope']) || undefined,
    connector_id: connectorId ? Number(connectorId) : undefined,
    unread: params.get('unread') === '1' || undefined,
  };

  // Чип: меняет свой параметр, остальные оставляет.
  const update = (patch: Partial<ChatFilter>) =>
    setParams(prev => {
      const next = new URLSearchParams(prev);
      for (const [key, value] of Object.entries(patch)) {
        if (value === undefined) next.delete(key);
        else next.set(key, value === true ? '1' : String(value));
      }
      return next;
    });

  // Квадрат: другой раздел или папка — чипы сбрасываются.
  const open = (target: { section: ChatSection } | { folder_id: number }) => {
    const [key, value] = Object.entries(target)[0];
    navigate(`/chat?${key}=${value}`);
  };

  return { filter, update, open, sectionOrder, setSectionOrder };
}

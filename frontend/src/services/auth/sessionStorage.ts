import type { Session } from './types';

export function loadSession(): Session | undefined {
  try {
    const raw = localStorage.getItem('session');
    if (!raw) return undefined;
    const session = JSON.parse(raw);
    return session?.token ? (session as Session) : undefined;
  } catch {
    return undefined;
  }
}

export function interfaceLanguage(code?: string | null): 'en' | 'ru' | undefined {
  const language = code?.toLowerCase().split(/[-_]/)[0];
  return language === 'en' || language === 'ru' ? language : undefined;
}

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useSelector } from 'react-redux';
import { useSearchParams } from 'react-router-dom';
import { selectCurrentSession } from '@/slices/authSlice';

export type LayoutTheme = 'classic' | 'modern' | 'workspace';
type LayoutMode = Exclude<LayoutTheme, 'classic'>;

interface ThemeContextType {
  layoutTheme: LayoutMode;
  setLayoutTheme: (theme: LayoutMode) => void;
}

const ThemeContext = createContext<ThemeContextType | null>(null);
const previewKey = 'fara.workspace.preview';

function parseMode(value: string | null): LayoutMode | undefined {
  return value === 'workspace' || value === 'modern' ? value : undefined;
}

export function useLayoutTheme() {
  const context = useContext(ThemeContext);
  if (!context) throw new Error('useLayoutTheme must be used within ThemeProvider');
  return context;
}

export function useWorkspaceLayout() {
  return useContext(ThemeContext)?.layoutTheme === 'workspace';
}

export function LayoutThemeProvider({ children }: { children: ReactNode }) {
  const session = useSelector(selectCurrentSession);
  const preferenceKey = `fara.layout.mode.${session?.user_id?.id ?? 'guest'}`;
  const [params, setParams] = useSearchParams();
  const urlPreview = import.meta.env.DEV ? parseMode(params.get('layout')) : undefined;
  const [preference, setPreference] = useState(() => parseMode(localStorage.getItem(preferenceKey)));
  const [preview, setPreview] = useState<LayoutMode | undefined>(() => {
    if (!import.meta.env.DEV) return;
    const value = sessionStorage.getItem(previewKey);
    return value === 'true' ? 'workspace' : value === 'false' ? 'modern' : parseMode(value);
  });
  const fromProfile = session?.user_id?.layout_theme === 'workspace' ? 'workspace' : 'modern';
  const layoutTheme = urlPreview ?? preview ?? preference ?? fromProfile;

  useEffect(() => {
    if (!urlPreview) return;
    sessionStorage.setItem(previewKey, urlPreview);
    setPreview(urlPreview);
  }, [urlPreview]);

  useEffect(() => {
    document.body.setAttribute('data-layout-theme', layoutTheme);
    return () => document.body.removeAttribute('data-layout-theme');
  }, [layoutTheme]);

  const setLayoutTheme = useCallback((mode: LayoutMode) => {
    localStorage.setItem(preferenceKey, mode);
    setPreference(mode);
    if (!import.meta.env.DEV) return;

    sessionStorage.removeItem(previewKey);
    setPreview(undefined);
    if (urlPreview) {
      setParams(current => {
        const next = new URLSearchParams(current);
        next.delete('layout');
        return next;
      }, { replace: true });
    }
  }, [preferenceKey, urlPreview, setParams]);

  const value = useMemo(() => ({ layoutTheme, setLayoutTheme }), [layoutTheme, setLayoutTheme]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

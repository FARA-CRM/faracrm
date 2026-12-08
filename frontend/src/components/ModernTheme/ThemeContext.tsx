import {
  createContext,
  useContext,
  useState,
  useEffect,
  useMemo,
  ReactNode,
} from 'react';
import { useLocalStorage } from '@mantine/hooks';
import { useSelector } from 'react-redux';
import { selectCurrentSession } from '@/slices/authSlice';

export type LayoutTheme = 'classic' | 'modern';

interface ThemeContextType {
  layoutTheme: LayoutTheme;
  newDesign: boolean;
  setNewDesign: (enabled: boolean) => void;
  setLayoutTheme: (theme: LayoutTheme) => void;
}

const ThemeContext = createContext<ThemeContextType | null>(null);

export function useLayoutTheme() {
  const context = useContext(ThemeContext);
  if (!context) {
    throw new Error('useLayoutTheme must be used within ThemeProvider');
  }
  return context;
}

export function useNewDesign() {
  return useContext(ThemeContext)?.newDesign ?? false;
}

interface ThemeProviderProps {
  children: ReactNode;
}

export function LayoutThemeProvider({ children }: ThemeProviderProps) {
  const session = useSelector(selectCurrentSession);
  const [newDesign, setNewDesign] = useLocalStorage({
    key: 'fara-new-design',
    defaultValue: false,
    getInitialValueInEffect: false,
  });

  const [layoutTheme, setLayoutTheme] = useState<LayoutTheme>(() => {
    // Инициализация из сессии (layout_theme приходит при логине)
    const fromSession = session?.user_id?.layout_theme;
    if (fromSession === 'classic' || fromSession === 'modern')
      return fromSession;
    return 'modern';
  });

  // // Синхронизация темы при загрузке/обновлении сессии
  // useEffect(() => {
  //   const fromSession = session?.user_id?.layout_theme;
  //   if (fromSession === 'classic' || fromSession === 'modern') {
  //     setLayoutTheme(fromSession);
  //   }
  // }, [session?.user_id?.layout_theme]);

  useEffect(() => {
    document.body.setAttribute('data-layout-theme', layoutTheme);
    document.body.toggleAttribute('data-new-design', newDesign);
  }, [layoutTheme, newDesign]);

  const contextValue = useMemo(
    () => ({ layoutTheme, setLayoutTheme, newDesign, setNewDesign }),
    [layoutTheme, newDesign, setNewDesign],
  );

  return (
    <ThemeContext.Provider value={contextValue}>
      {children}
    </ThemeContext.Provider>
  );
}

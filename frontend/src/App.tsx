import { store } from '@store/store';
import { MantineProvider, v8CssVariablesResolver } from '@mantine/core';
import { DatesProvider } from '@mantine/dates';
import { Notifications } from '@mantine/notifications';
import { Provider } from 'react-redux';
import { BrowserRouter } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Layout } from '@/layout/Layout';
import { theme } from './theme';
import { ApiErrorModal } from './components/ErrorModal/ErrorModal';
import { AccountLanguageGate } from './components/LanguageSelector/AccountLanguageGate';
import { BrandingHead } from './components/BrandingHead';
// import { ApiErrorModal } from './components/ErrorModal';

export default function App() {
  const { i18n } = useTranslation();
  // i18n.language может быть 'en-US' — dayjs/Mantine ждут 'en'
  const datesLocale = (i18n.language || 'en').split('-')[0];

  // Резолвер возвращает дореформенный (v8) вид.
  return (
    <MantineProvider
      theme={theme}
      cssVariablesResolver={v8CssVariablesResolver}>
      <DatesProvider settings={{ locale: datesLocale, firstDayOfWeek: 1 }}>
        <Notifications position="bottom-right" zIndex={1000} />
        <Provider store={store}>
          {/* Подменяет favicon, <title> и PWA-манифест в рантайме под
              настройки текущей компании (Company.favicon_id / Company.app_title).
              Должен жить внутри <Provider>, т.к. использует RTK Query. */}
          <BrandingHead />
          {/* Отложенные переходы управляются в FaraRouters. */}
          <BrowserRouter useTransitions={false}>
            <AccountLanguageGate>
              <Layout />
            </AccountLanguageGate>
            <ApiErrorModal />
          </BrowserRouter>
        </Provider>
      </DatesProvider>
    </MantineProvider>
  );
}

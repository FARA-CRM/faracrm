import { useEffect, useState, type ReactNode } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { useTranslation } from 'react-i18next';
import LoadingScreen from '@/components/LoadingScreen/LoadingScreen';
import { useGetSessionLanguageQuery } from '@/services/auth/auth';
import { interfaceLanguage } from '@/services/auth/sessionStorage';
import { selectCurrentSession, setSessionLanguage } from '@/slices/authSlice';

export function AccountLanguageGate({ children }: { children: ReactNode }) {
  const session = useSelector(selectCurrentSession);
  const dispatch = useDispatch();
  const { i18n } = useTranslation();
  const token = session?.token;
  const [readyToken, setReadyToken] = useState<string>();
  const legacySession = Boolean(token && !session?.user_id.lang_code);
  const { currentData, isError } = useGetSessionLanguageQuery(token ?? '', {
    skip: !legacySession,
  });

  const profileCode = session?.user_id.lang_code || currentData?.code;
  const desired = token ? interfaceLanguage(profileCode) : undefined;

  useEffect(() => {
    if (!token || !profileCode) return;
    if (legacySession) dispatch(setSessionLanguage({ token, code: profileCode }));
    if (desired && desired !== interfaceLanguage(i18n.language)) {
      void i18n.changeLanguage(desired);
    }
  }, [desired, dispatch, i18n, legacySession, profileCode, token]);

  const ready =
    !(legacySession && !currentData && !isError) &&
    (!desired || desired === interfaceLanguage(i18n.language));

  useEffect(() => {
    if (ready) setReadyToken(token);
  }, [ready, token]);

  if (token && readyToken !== token && !ready) return <LoadingScreen />;

  return children;
}

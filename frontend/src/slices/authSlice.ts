import { createSlice, PayloadAction } from '@reduxjs/toolkit';
import { loadSession } from '@/services/auth/sessionStorage';
import type { Session } from '@services/auth/types';
import { RootState } from '@store/store';

type AuthState = {
  session?: Session;
};

const initialState: AuthState = {
  session: loadSession(),
};

const slice = createSlice({
  name: 'auth',
  initialState,
  reducers: {
    storeSession: (
      state,
      { payload: { session } }: PayloadAction<{ session: Session }>,
    ) => {
      localStorage.setItem('session', JSON.stringify(session));
      state.session = session;
    },

    setSessionLanguage: (
      state,
      { payload: { token, code } }: PayloadAction<{ token: string; code: string }>,
    ) => {
      if (state.session?.token !== token || state.session.user_id.lang_code === code) return;
      state.session.user_id.lang_code = code;
      localStorage.setItem('session', JSON.stringify(state.session));
    },

    logOut: () => {
      const language = localStorage.getItem('i18nextLng');
      localStorage.clear();
      if (language) localStorage.setItem('i18nextLng', language);
      return { session: undefined };
    },
  },
});

export const { storeSession, setSessionLanguage, logOut } = slice.actions;

export default slice.reducer;

export const selectCurrentSession = (state: RootState) => state.auth.session;
export const selectIsLoggedIn = (state: RootState) => state.auth.session?.token;

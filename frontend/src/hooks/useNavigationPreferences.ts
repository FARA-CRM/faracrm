import { useMemo } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { selectCurrentSession, storeSession } from '@/slices/authSlice';
import { useReadQuery, useUpdateMutation } from '@/services/api/crudApi';

interface NavPrefs<T extends string> {
  order: T[];
  hidden: T[];
}

function parsePrefs<T extends string>(
  raw: unknown,
  fallback: T[],
): NavPrefs<T> {
  if (!raw || typeof raw !== 'object') {
    return { order: fallback, hidden: [] };
  }
  const obj = raw as Record<string, unknown>;
  const known = new Set(fallback);
  const rawOrder = Array.isArray(raw) ? raw : obj.order;
  const cleanOrder = Array.isArray(rawOrder)
    ? rawOrder.filter((x): x is T => known.has(x))
    : [];
  const cleanHidden = Array.isArray(obj.hidden)
    ? fallback.filter(x => (obj.hidden as unknown[]).includes(x))
    : [];

  return {
    order: [...new Set([...cleanOrder, ...fallback])],
    hidden: cleanHidden.length === fallback.length ? [] : cleanHidden,
  };
}

export function useNavigationPreferences<T extends string>(
  sectionKey: string,
  fallback: T[],
) {
  const dispatch = useDispatch();
  const session = useSelector(selectCurrentSession);
  const uid = session?.user_id?.id;

  const { data: res } = useReadQuery(
    { model: 'users', id: uid ?? 0, fields: ['id', 'ui_preferences'] },
    { skip: !uid },
  );
  const [patchUser] = useUpdateMutation();

  const allPrefs = useMemo(() => {
    const src = res?.data?.ui_preferences ?? session?.user_id?.ui_preferences;
    return src && typeof src === 'object' && !Array.isArray(src)
      ? (src as Record<string, unknown>)
      : {};
  }, [res?.data?.ui_preferences, session?.user_id?.ui_preferences]);

  const { order, hidden } = useMemo(
    () => parsePrefs(allPrefs[sectionKey], fallback),
    [allPrefs, sectionKey, fallback],
  );

  const savePreferences = async (nextOrder: T[], nextHidden: T[]) => {
    if (!uid || !session) return;

    const updatedPrefs = {
      ...allPrefs,
      [sectionKey]: { order: nextOrder, hidden: nextHidden },
    };

    dispatch(
      storeSession({
        session: {
          ...session,
          user_id: { ...session.user_id, ui_preferences: updatedPrefs },
        },
      }),
    );

    try {
      await patchUser({
        model: 'users',
        id: uid,
        values: { ui_preferences: updatedPrefs },
      }).unwrap();
    } catch {
      dispatch(storeSession({ session }));
    }
  };

  return { order, hidden, savePreferences };
}

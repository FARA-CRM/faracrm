import { useSyncExternalStore } from 'react';
import { useSelector } from 'react-redux';
import { selectCurrentSession } from '@/slices/authSlice';

// просто визуально редактирование как будто для всех разделов
// а по факту для системных, как сделать так чтобы было сразу понятно что это настройки системных
const PREFERENCES_CHANGED = 'fara-navigation-preferences-changed';

function subscribe(listener: () => void) {
  window.addEventListener(PREFERENCES_CHANGED, listener);
  window.addEventListener('storage', listener);
  return () => {
    window.removeEventListener(PREFERENCES_CHANGED, listener);
    window.removeEventListener('storage', listener);
  };
}

function readPreferences<Id extends string>(
  value: string | null,
  defaults: Id[],
) {
  const validIds = (ids: unknown) =>
    Array.isArray(ids) ? defaults.filter(id => ids.includes(id)) : [];
  try {
    const saved = value ? JSON.parse(value) : null;
    // The first chat editor stored just the order, as an array.
    const order = Array.isArray(saved) ? saved : saved?.order;
    const known = new Set(defaults);
    const orderedIds = Array.isArray(order)
      ? order.filter((id): id is Id => known.has(id))
      : [];
    const hidden = validIds(saved?.hidden);
    return {
      order: [...new Set([...orderedIds, ...defaults])],
      hidden: hidden.length === defaults.length ? [] : hidden,
    };
  } catch {
    return { order: defaults, hidden: [] as Id[] };
  }
}

export function useNavigationPreferences<Id extends string>(
  namespace: string,
  defaults: Id[],
) {
  const userId = useSelector(selectCurrentSession)?.user_id?.id;
  const key = `${namespace}:${userId ?? 'anonymous'}`;
  const value = useSyncExternalStore(subscribe, () =>
    window.localStorage.getItem(key),
  );
  const { order, hidden } = readPreferences(value, defaults);
  return {
    order,
    hidden,
    savePreferences: (nextOrder: Id[], nextHidden: Id[]) => {
      window.localStorage.setItem(
        key,
        JSON.stringify({ order: nextOrder, hidden: nextHidden }),
      );
      window.dispatchEvent(new Event(PREFERENCES_CHANGED));
    },
  };
}

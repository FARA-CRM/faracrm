import { createContext, useContext } from 'react';

interface HeaderSlot {
  model: string;
  node: HTMLElement | null;
  toolbarInHeader: boolean;
}

// Только активный вид своей модели может разместить действия в шапке.
export const HeaderSlotContext = createContext<HeaderSlot | null>(null);

export function useHeaderSlot(model: string) {
  const slot = useContext(HeaderSlotContext);
  return slot?.model === model ? slot.node : null;
}

export function useHeaderToolbar(model: string) {
  const slot = useContext(HeaderSlotContext);
  return slot?.model === model && slot.toolbarInHeader;
}

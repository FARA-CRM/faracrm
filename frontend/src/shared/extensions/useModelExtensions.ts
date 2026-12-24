import { useEffect, useState } from 'react';
import { modelsConfig } from '@/config/models';

/**
 * Пользовательские модули frontend/src/business/<имя>/index.ts(x) — фронтовый
 * аналог автодискавера backend/business (*_ext.py): ядро о них не знает,
 * сборка подхватывает их глобом, а сами они регистрируют расширения через
 * registerExtension / registerFormTab. Правки core-файлов не нужны,
 * обновление ядра их не затирает. Ключи глоба Vite отдаёт отсортированными
 * по пути; папки нет — объект пустой. См. docs/dist/frontend/extensions.md.
 */
const businessModules = import.meta.glob([
  '../../business/*/index.ts',
  '../../business/*/index.tsx',
]);

/**
 * Расширения ядра от модулей — файл extensions.ts(x) в корне fara_<модуль>:
 * то, что модуль даёт всем моделям сразу (источник печати для кнопки
 * «Печать» и т.п.), а не конкретной форме. Подхватываются глобом, как
 * business-модули, — ядро о них не знает; регистрируются сами
 * (registerPrintProvider, …).
 */
const moduleExtensions = import.meta.glob([
  '../../fara_*/extensions.ts',
  '../../fara_*/extensions.tsx',
]);

const loadedModels = new Set<string>();
const pendingModels = new Map<string, Promise<void>>();

let globalExtensionsLoaded = false;
let pendingGlobalExtensions: Promise<void> | null = null;

/**
 * Глобальные модули (fara_* и business/*) не зависят от конкретной модели.
 * Загружаем их строго один раз за сессию:
 * 1. Скачиваем и регистрируем расширения системных модулей параллельно.
 * 2. Бизнес-модули запускаем строго после них и по порядку (по алфавиту путей),
 *    чтобы сохранить их приоритет над ядром.
 */
function ensureGlobalExtensions(): Promise<void> {
  if (globalExtensionsLoaded) return Promise.resolve();
  if (pendingGlobalExtensions) return pendingGlobalExtensions;

  pendingGlobalExtensions = (async () => {
    await Promise.all(Object.values(moduleExtensions).map(load => load()));

    // Запускаем по порядку (ключи import.meta.glob уже отсортированы Vite)
    for (const load of Object.values(businessModules)) {
      await load();
    }
    globalExtensionsLoaded = true;
  })().finally(() => {
    pendingGlobalExtensions = null;
  });

  return pendingGlobalExtensions;
}

async function loadModelOnlyExtensions(model: string) {
  const loaders = modelsConfig[model]?.extensions ?? [];
  await Promise.all(loaders.map(load => load()));
}

function ensureModelExtensions(model: string): Promise<void> {
  if (loadedModels.has(model) && globalExtensionsLoaded) {
    return Promise.resolve();
  }

  const pending = pendingModels.get(model);
  if (pending) return pending;

  const request = (async () => {
    // Сначала грузим расширения самой модели из ядра, затем глобальные слои (с приоритетом business)
    await loadModelOnlyExtensions(model);
    await ensureGlobalExtensions();
    loadedModels.add(model);
  })().finally(() => {
    pendingModels.delete(model);
  });

  pendingModels.set(model, request);
  return request;
}

/** Форма должна знать поля расширений до отправки первого запроса записи. */
export function useModelExtensions(
  model: string,
  retryTrigger: number = 0,
): boolean {
  const [loadedFor, setLoadedFor] = useState<string | null>(null);
  const loaded =
    (loadedModels.has(model) && globalExtensionsLoaded) || loadedFor === model;

  useEffect(() => {
    if (loaded) return;
    let cancelled = false;

    ensureModelExtensions(model).then(
      () => {
        if (!cancelled) setLoadedFor(model);
      },
      error => {
        if (!cancelled) console.error('Failed to load model extensions', error);
      },
    );

    return () => {
      cancelled = true;
    };
  }, [model, loaded, retryTrigger]);

  return loaded;
}

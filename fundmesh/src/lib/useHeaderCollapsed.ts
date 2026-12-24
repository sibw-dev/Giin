import { useCallback, useState } from 'react';

export const HEADER_BRAND_TITLE = 'メクル（Mekuru）';
export const HEADER_BRAND_TAGLINE = '政治資金フロー可視化';

const STORAGE_KEY = 'mekuru_header_collapsed';

function readInitialCollapsed(): boolean {
  if (typeof window === 'undefined') return false;
  try {
    return window.localStorage.getItem(STORAGE_KEY) === '1';
  } catch {
    return false;
  }
}

export function useHeaderCollapsed(): [boolean, (next: boolean) => void] {
  const [collapsed, setCollapsedState] = useState<boolean>(readInitialCollapsed);

  const setCollapsed = useCallback((next: boolean) => {
    setCollapsedState(next);
    if (typeof window === 'undefined') return;
    try {
      window.localStorage.setItem(STORAGE_KEY, next ? '1' : '0');
    } catch {
      // Ignore storage quota/privacy mode errors
    }
  }, []);

  return [collapsed, setCollapsed];
}

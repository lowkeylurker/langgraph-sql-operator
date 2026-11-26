import { useCallback, useState } from "react";
import type { ThemeMode } from "../lib/types";

const THEME_STORAGE_KEY = "qg-theme-mode";

function resolveInitialTheme(): ThemeMode {
  const attr = document.documentElement.dataset.mode;
  if (attr === "light" || attr === "dark") {
    return attr;
  }
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function useThemeMode(): {
  themeMode: ThemeMode;
  toggleTheme: () => void;
} {
  const [themeMode, setThemeMode] = useState<ThemeMode>(resolveInitialTheme);

  const toggleTheme = useCallback(() => {
    setThemeMode((prev) => {
      const next: ThemeMode = prev === "dark" ? "light" : "dark";
      document.documentElement.dataset.mode = next;
      try {
        localStorage.setItem(THEME_STORAGE_KEY, next);
      } catch {
        // Ignore storage errors
      }
      return next;
    });
  }, []);

  return { themeMode, toggleTheme };
}

import { createContext, useContext, useState, type ReactNode } from "react";
import translations from "./translations.json";

export type Language = "vi" | "en";
const dictionary: Record<string, string> = translations;
const vietnamese: Record<string, string> = Object.fromEntries(Object.entries(dictionary).map(([vi, en]) => [en, vi]));
const storageKey = "vendoai.language";
function initialLanguage(): Language {
  try { return localStorage.getItem(storageKey) === "en" ? "en" : "vi"; }
  catch { return "vi"; }
}
let currentLanguage: Language = initialLanguage();
export const getLanguage = () => currentLanguage;
export const getLocale = () => currentLanguage === "vi" ? "vi-VN" : "en-US";

// Preserve surrounding whitespace when translating text beside dynamic values.
export function t(text: string): string {
  const key = text.trim();
  if (currentLanguage === "vi") {
    const translated = vietnamese[key];
    return translated ? text.replace(key, translated) : text;
  }
  return dictionary[key] ? text.replace(key, dictionary[key]) : text;
}

const LanguageContext = createContext({ language: currentLanguage, toggleLanguage: () => {} });
export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState<Language>(currentLanguage);
  function toggleLanguage() {
    const next = language === "vi" ? "en" : "vi";
    currentLanguage = next;
    document.documentElement.lang = next;
    try { localStorage.setItem(storageKey, next); } catch { /* Storage may be disabled. */ }
    setLanguage(next);
  }
  document.documentElement.lang = language;
  return <LanguageContext.Provider value={{ language, toggleLanguage }}>{children}</LanguageContext.Provider>;
}
export const useLanguage = () => useContext(LanguageContext);

export function LanguageSwitch() {
  const { language, toggleLanguage } = useLanguage();
  return (
    <button className="language-switch" type="button" onClick={toggleLanguage}
      aria-label={language === "vi" ? "Switch to English" : "Chuyển sang tiếng Việt"}
      title={language === "vi" ? "Switch to English" : "Chuyển sang tiếng Việt"}>
      <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
        <circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3a18 18 0 0 1 0 18 18 18 0 0 1 0-18" />
      </svg>
      <span className={language === "vi" ? "selected" : ""}>VI</span>
      <span aria-hidden="true">/</span>
      <span className={language === "en" ? "selected" : ""}>EN</span>
    </button>
  );
}

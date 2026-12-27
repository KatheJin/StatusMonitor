import { languages, type Lang } from "./i18n";
export type Selection = { lang: Lang; id: string; start: number; end: number };
export const textFor = (lang: Lang) => (zh: string, ja: string, en: string) => [zh,ja,en][languages.indexOf(lang)];
export const roleNames = (lang: Lang): Record<string,string> => {
  const t=textFor(lang);
  return {gateway:t("网关","ゲートウェイ","Gateway"),ref1:t("参考 1","参照先 1","Reference 1"),ref2:t("参考 2","参照先 2","Reference 2")};
};

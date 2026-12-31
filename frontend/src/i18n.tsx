import { Fragment } from "react";
import type { ReactNode } from "react";
import { VI } from "./vi";

/**
 * What the app says, in Vietnamese or English.
 *
 * In the code every text is in English; vi.ts has the Vietnamese for each of them, and a text that is not in there does
 * not compile. {name} in a text stands for a value. Two English texts that are the same but need a different Vietnamese
 * one are told apart by a word after a bar: "Total|items". That word is never shown.
 */
export type Language = "vi" | "en";
export type Text = keyof typeof VI;

type Names<T extends string> = T extends `${string}{${infer Name}}${infer Rest}` ? Name | Names<Rest> : never;
type Values<T extends Text, V> = [Names<T>] extends [never] ? [] : [values: Record<Names<T>, V>];

let language: Language = "vi";

export const currentLanguage = () => language;

export function setLanguage(next: Language) {
  language = next;
  document.documentElement.lang = next;
}

const pattern = (text: Text) => (language === "vi" ? VI[text] : text.replace(/\|.*$/, ""));

/** This text in the chosen language. */
export function tr<T extends Text>(text: T, ...[values]: Values<T, string | number>): string {
  return pattern(text).replace(/\{(\w+)\}/g, (_, name: string) => String((values as Record<string, string | number>)[name]));
}

/** The same for a text with something in it that is more than letters: a name in bold, a link. */
export function rich<T extends Text>(text: T, ...[values]: Values<T, ReactNode>): ReactNode {
  return pattern(text)
    .split(/(\{\w+\})/)
    .map((part, i) => <Fragment key={i}>{part.startsWith("{") ? (values as Record<string, ReactNode>)[part.slice(1, -1)] : part}</Fragment>);
}

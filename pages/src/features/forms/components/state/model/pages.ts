import type {FormItem} from '@/features/forms/api';
import {isQuestion} from './items';

/** The form split at its page breaks; empty pages are dropped, and there is always at least one page. */
export function splitPages(items: FormItem[]): FormItem[][] {
  const pages: FormItem[][] = [[]];
  for (const item of items) {
    if (item.type === 'page_break') {
      pages.push([]);
    } else {
      pages[pages.length - 1].push(item);
    }
  }
  const nonEmpty = pages.filter((page) => page.length > 0);
  return nonEmpty.length ? nonEmpty : [[]];
}

/** Question id -> index of the page it is on. */
export function pageIndexById(pages: FormItem[][]): Record<string, number> {
  const index: Record<string, number> = {};
  pages.forEach((page, pageNumber) => {
    for (const item of page) {
      if (isQuestion(item)) index[item.id] = pageNumber;
    }
  });
  return index;
}

/** The first page holding one of `ids`, or null when none of them is on a page. */
export function firstPageWith(ids: string[], index: Record<string, number>): number | null {
  const pages = ids.map((id) => index[id]).filter((page): page is number => page !== undefined);
  return pages.length ? Math.min(...pages) : null;
}

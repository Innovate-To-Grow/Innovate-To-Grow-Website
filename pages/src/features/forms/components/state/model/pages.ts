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

type RowKind = 'compact' | 'contacts' | 'full';

function rowKind(item: FormItem): RowKind {
  if (!isQuestion(item)) return 'full';
  switch (item.type) {
    case 'email':
    case 'phone':
      return 'contacts';
    case 'full_name':
      return item.source === 'member_profile' ? 'compact' : 'full';
    case 'paragraph':
    case 'file_upload':
    case 'consent':
    case 'checkboxes':
    case 'single_choice':
    case 'linear_scale':
    case 'rating':
      return 'full';
    default:
      return 'compact';
  }
}

/** Keep consecutive short fields and contact selectors together. Never reorder a question around a section. */
export function groupPageItems(items: FormItem[]) {
  const groups: {kind: RowKind; items: FormItem[]}[] = [];
  for (const item of items) {
    const kind = rowKind(item);
    const last = groups.at(-1);
    if (kind !== 'full' && last?.kind === kind) last.items.push(item);
    else groups.push({kind, items: [item]});
  }
  // A single name and a single contact can share a row. Keep a pair of contacts together when both exist.
  return groups.reduce<typeof groups>((rows, group) => {
    const last = rows.at(-1);
    if (last?.items.length === 1 && group.items.length === 1 && last.kind !== 'full' && group.kind !== 'full') {
      last.kind = 'contacts';
      last.items.push(group.items[0]);
    } else {
      rows.push(group);
    }
    return rows;
  }, []);
}

import type {
  FormMemberContext,
  FormMemberEmail,
  FormMemberPhone,
  FormProfileTextKey,
} from '@/features/forms/api';

/** Contacts a form added, verified or removed: shown at once, before (or without) a fresh member context. */
export interface ContactPatch<T> {
  added?: T[];
  verified?: string[];
  removed?: string[];
}

/** An account change made from a form (or simulated by a preview). */
export interface MemberPatch {
  profile?: Partial<Record<FormProfileTextKey, string>>;
  emails?: ContactPatch<FormMemberEmail>;
  phones?: ContactPatch<FormMemberPhone>;
}

const mergeContacts = <T>(left: ContactPatch<T> = {}, right: ContactPatch<T> = {}): ContactPatch<T> => ({
  added: [...(left.added ?? []), ...(right.added ?? [])],
  verified: [...(left.verified ?? []), ...(right.verified ?? [])],
  removed: [...(left.removed ?? []), ...(right.removed ?? [])],
});

export function mergePatches(left: MemberPatch, right: MemberPatch): MemberPatch {
  return {
    profile: {...left.profile, ...right.profile},
    emails: mergeContacts(left.emails, right.emails),
    phones: mergeContacts(left.phones, right.phones),
  };
}

function applyContacts<T extends {id: string; verified: boolean}>(
  base: T[] | undefined,
  patch: ContactPatch<T> | undefined,
): T[] | undefined {
  if (!base || !patch) return base;
  const removed = new Set(patch.removed ?? []);
  const verified = new Set(patch.verified ?? []);
  const known = new Set(base.map((contact) => contact.id));
  const added = (patch.added ?? []).filter((contact) => !known.has(contact.id));
  return [...base, ...added]
    .filter((contact) => !removed.has(contact.id))
    .map((contact) => (verified.has(contact.id) && !contact.verified ? {...contact, verified: true} : contact));
}

/** The member context with a form's own account changes applied (the server's next answer replaces it). */
export function applyMemberPatch(member: FormMemberContext | null, patch: MemberPatch | null): FormMemberContext | null {
  if (!member || !patch) return member;
  return {
    ...member,
    profile: {...member.profile, ...patch.profile},
    emails: applyContacts(member.emails, patch.emails),
    phones: applyContacts(member.phones, patch.phones),
  };
}

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

export type OwnedLink = {
  slug: string;
  token: string;
};

type OwnedLinks = {
  links: OwnedLink[];
  remember: (slug: string, token: string) => void;
  forget: (slugs: string[]) => void;
};

const storageKey = "shrt.owned-links";
const OwnedLinksContext = createContext<OwnedLinks | null>(null);

function load(): OwnedLink[] {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(storageKey) ?? "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function save(links: OwnedLink[]) {
  try {
    localStorage.setItem(storageKey, JSON.stringify(links));
  } catch {
    return;
  }
}

export function OwnedLinksProvider({ children }: { children: ReactNode }) {
  const [links, setLinks] = useState(load);

  useEffect(() => save(links), [links]);

  const remember = useCallback((slug: string, token: string) => {
    setLinks((current) => [{ slug, token }, ...current.filter((link) => link.slug !== slug)]);
  }, []);

  const forget = useCallback((slugs: string[]) => {
    setLinks((current) => current.filter((link) => !slugs.includes(link.slug)));
  }, []);

  return <OwnedLinksContext value={{ links, remember, forget }}>{children}</OwnedLinksContext>;
}

export function useOwnedLinks(): OwnedLinks {
  const owned = useContext(OwnedLinksContext);
  if (!owned) {
    throw new Error("useOwnedLinks must be used inside OwnedLinksProvider");
  }
  return owned;
}

export function useManageToken(slug: string): string | undefined {
  return useOwnedLinks().links.find((link) => link.slug === slug)?.token;
}

export function manageUrl(slug: string, token: string): string {
  return `${window.location.origin}/l/${encodeURIComponent(slug)}#t=${token}`;
}

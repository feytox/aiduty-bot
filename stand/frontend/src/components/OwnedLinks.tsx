import { useEffect, useMemo } from "react";
import { Link } from "react-router";
import { maxOwnedLookup, useOwnedLinkList } from "../api/links";
import { errorMessage } from "../api/errors";
import { displayUrl, formatRelative, isExpired } from "../lib/format";
import { useOwnedLinks } from "../lib/owned";
import type { Link as ShortLink } from "../api/client";

export function OwnedLinks() {
  const { links: owned, forget } = useOwnedLinks();
  const slugs = useMemo(() => owned.map((link) => link.slug), [owned]);
  const list = useOwnedLinkList(slugs);

  useEffect(() => {
    if (!list.data || list.isFetching) return;
    const found = new Set(list.data.map((link) => link.slug));
    const missing = slugs.slice(0, maxOwnedLookup).filter((slug) => !found.has(slug));
    if (missing.length > 0) {
      forget(missing);
    }
  }, [list.data, list.isFetching, slugs, forget]);

  return (
    <section className="owned">
      <header className="section-head">
        <h2>Мои ссылки</h2>
        {owned.length > 0 && <span className="count">{owned.length}</span>}
      </header>

      {owned.length === 0 && <p className="empty">Пока пусто</p>}
      {list.isError && <p className="form-error">{errorMessage(list.error)}</p>}
      {list.isPending && owned.length > 0 && <p className="empty">Загрузка...</p>}

      {list.data && list.data.length > 0 && (
        <ul className="rows">
          {orderBy(list.data, slugs).map((link) => (
            <li key={link.slug}>
              <OwnedLinkRow link={link} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function OwnedLinkRow({ link }: { link: ShortLink }) {
  const expired = isExpired(link.expires_at);

  return (
    <Link to={`/l/${link.slug}`} className="row" data-expired={expired}>
      <span className="row-main">
        <span className="mono row-slug">/{link.slug}</span>
        <span className="row-target">{displayUrl(link.target_url)}</span>
      </span>
      {link.expires_at && (
        <span className="row-meta">
          <span className={expired ? "tag danger" : "tag"}>
            {expired ? "истекла" : formatRelative(link.expires_at)}
          </span>
        </span>
      )}
    </Link>
  );
}

function orderBy(links: ShortLink[], slugs: string[]): ShortLink[] {
  const position = new Map(slugs.map((slug, index) => [slug, index]));
  return [...links].sort((a, b) => (position.get(a.slug) ?? 0) - (position.get(b.slug) ?? 0));
}

import { useEffect } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { isNotFound } from "../api/client";
import { errorMessage } from "../api/errors";
import { useLink } from "../api/links";
import { CopyButton } from "../components/CopyButton";
import { ManagePanel } from "../components/ManagePanel";
import { EditLinkForm } from "../components/EditLinkForm";
import { displayUrl, formatDateTime, formatRelative, isExpired } from "../lib/format";
import { useManageToken, useOwnedLinks } from "../lib/owned";

export function LinkPage() {
  const { slug = "" } = useParams();
  useTokenFromHash(slug);
  const token = useManageToken(slug);
  const query = useLink(slug);

  if (query.isPending) {
    return <p className="empty">Загрузка...</p>;
  }
  if (query.isError) {
    return (
      <section className="notice">
        <h1 className="mono">/{slug}</h1>
        <p className="lede">{isNotFound(query.error) ? "Не найдена" : errorMessage(query.error)}</p>
        <Link to="/" className="button ghost">
          на главную
        </Link>
      </section>
    );
  }

  const link = query.data;
  const expired = isExpired(link.expires_at);

  return (
    <>
      <Link to="/" className="back">
        назад
      </Link>

      <section className="detail">
        <div className="detail-head">
          <h1 className="mono detail-slug">{displayUrl(link.short_url)}</h1>
          <CopyButton value={link.short_url} className="button primary small" />
        </div>
        <a className="target-line" href={link.target_url} target="_blank" rel="noreferrer">
          {link.target_url}
        </a>

        <dl className="stats">
          <div>
            <dt>создана</dt>
            <dd>{formatDateTime(link.created_at)}</dd>
          </div>
          <div>
            <dt>срок</dt>
            <dd className={expired ? "danger-text" : undefined}>
              {link.expires_at
                ? `${expired ? "истекла" : "до"} ${formatDateTime(link.expires_at)}`
                : "бессрочно"}
              {link.expires_at && !expired && <span className="muted"> ({formatRelative(link.expires_at)})</span>}
            </dd>
          </div>
        </dl>
      </section>

      {token ? (
        <>
          <EditLinkForm key={link.slug} link={link} token={token} />
          <ManagePanel slug={link.slug} token={token} />
        </>
      ) : (
        <p className="readonly">Только просмотр</p>
      )}
    </>
  );
}

function useTokenFromHash(slug: string) {
  const location = useLocation();
  const navigate = useNavigate();
  const { remember } = useOwnedLinks();

  useEffect(() => {
    const token = new URLSearchParams(location.hash.slice(1)).get("t");
    if (!token) return;
    remember(slug, token);
    navigate({ pathname: location.pathname, search: location.search }, { replace: true });
  }, [slug, location.hash, location.pathname, location.search, navigate, remember]);
}

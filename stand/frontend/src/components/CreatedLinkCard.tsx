import { Link } from "react-router";
import type { CreatedLink } from "../api/client";
import { displayUrl, formatDateTime } from "../lib/format";
import { manageUrl } from "../lib/owned";
import { CopyButton } from "./CopyButton";

type Props = {
  created: CreatedLink;
  onDismiss: () => void;
};

export function CreatedLinkCard({ created, onDismiss }: Props) {
  const { link, manage_token: token } = created;

  return (
    <section className="created" aria-live="polite">
      <div className="created-head">
        <span className="eyebrow">готово</span>
        <button type="button" className="button text" onClick={onDismiss}>
          закрыть
        </button>
      </div>
      <div className="created-url">
        <a href={link.short_url} target="_blank" rel="noreferrer" className="mono strong">
          {displayUrl(link.short_url)}
        </a>
        <CopyButton value={link.short_url} className="button primary small" />
      </div>
      <p className="target-line">
        {displayUrl(link.target_url)}
      </p>
      {link.expires_at && <p className="muted small">до {formatDateTime(link.expires_at)}</p>}
      <div className="manage-hint">
        <p>Ссылка управления показывается один раз.</p>
        <div className="manage-actions">
          <CopyButton value={manageUrl(link.slug, token)} label="ссылка управления" />
          <Link to={`/l/${link.slug}`} className="button ghost">
            открыть
          </Link>
        </div>
      </div>
    </section>
  );
}

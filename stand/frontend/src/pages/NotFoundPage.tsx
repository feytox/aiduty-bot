import { Link, useLocation } from "react-router";
import { useLink } from "../api/links";
import { formatDateTime, isExpired } from "../lib/format";

export function NotFoundPage() {
  const { pathname } = useLocation();
  const slug = pathname.split("/").filter(Boolean).length === 1 ? decodeURIComponent(pathname.slice(1)) : "";

  return (
    <section className="notice">
      <p className="eyebrow">404</p>
      <h1 className="mono">{pathname}</h1>
      {slug ? <SlugStatus slug={slug} /> : <p className="lede">Страница не найдена</p>}
      <Link to="/" className="button ghost">
        на главную
      </Link>
    </section>
  );
}

function SlugStatus({ slug }: { slug: string }) {
  const query = useLink(slug);

  if (query.data?.expires_at && isExpired(query.data.expires_at)) {
    return <p className="lede">Истекла {formatDateTime(query.data.expires_at)}</p>;
  }
  if (query.isPending) {
    return <p className="lede">&nbsp;</p>;
  }
  return <p className="lede">Ссылка не найдена</p>;
}

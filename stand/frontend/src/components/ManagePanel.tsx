import { useState } from "react";
import { useNavigate } from "react-router";
import { errorMessage } from "../api/errors";
import { useDeleteLink } from "../api/links";
import { manageUrl } from "../lib/owned";
import { CopyButton } from "./CopyButton";

type Props = {
  slug: string;
  token: string;
};

export function ManagePanel({ slug, token }: Props) {
  const [confirming, setConfirming] = useState(false);
  const navigate = useNavigate();
  const remove = useDeleteLink(slug, token, () => navigate("/", { replace: true }));

  return (
    <section className="panel">
      <h2>Управление</h2>
      <div className="manage-row">
        <p className="muted">Ссылка управления</p>
        <CopyButton value={manageUrl(slug, token)} label="копировать" />
      </div>
      <div className="manage-row">
        <p className="muted">Удалить ссылку</p>
        {confirming ? (
          <span className="confirm">
            <button type="button" className="button danger" onClick={() => remove.mutate()} disabled={remove.isPending}>
              удалить навсегда
            </button>
            <button type="button" className="button text" onClick={() => setConfirming(false)}>
              отмена
            </button>
          </span>
        ) : (
          <button type="button" className="button ghost danger-text" onClick={() => setConfirming(true)}>
            удалить
          </button>
        )}
      </div>
      {remove.isError && <p className="form-error">{errorMessage(remove.error)}</p>}
    </section>
  );
}

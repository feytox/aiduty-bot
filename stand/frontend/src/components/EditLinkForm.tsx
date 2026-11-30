import { useState, type FormEvent } from "react";
import type { Link } from "../api/client";
import { errorMessage } from "../api/errors";
import { useUpdateLink } from "../api/links";
import { expiryFromISO, expiryToISO } from "../lib/expiry";
import { ExpiryField } from "./ExpiryField";

type Props = {
  link: Link;
  token: string;
};

export function EditLinkForm({ link, token }: Props) {
  const [targetUrl, setTargetUrl] = useState(link.target_url);
  const [expiry, setExpiry] = useState(() => expiryFromISO(link.expires_at));
  const update = useUpdateLink(link.slug, token);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    update.mutate({ target_url: targetUrl.trim(), expires_at: expiryToISO(expiry) });
  };

  return (
    <form className="panel" onSubmit={submit}>
      <h2>Изменить</h2>
      <label className="field">
        <span className="field-label">адрес</span>
        <input
          className="input"
          type="text"
          inputMode="url"
          spellCheck={false}
          value={targetUrl}
          onChange={(event) => {
            setTargetUrl(event.target.value);
            update.reset();
          }}
          required
        />
      </label>
      <div className="field">
        <label className="field-label" htmlFor="edit-expiry">
          срок
        </label>
        <ExpiryField
          id="edit-expiry"
          value={expiry}
          onChange={(value) => {
            setExpiry(value);
            update.reset();
          }}
        />
      </div>
      <div className="form-actions">
        <button className="button primary" type="submit" disabled={update.isPending}>
          Сохранить
        </button>
        {update.isSuccess && <span className="ok">сохранено</span>}
        {update.isError && <span className="form-error inline">{errorMessage(update.error)}</span>}
      </div>
    </form>
  );
}

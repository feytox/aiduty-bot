import { useState, type FormEvent } from "react";
import { useCreateLink } from "../api/links";
import { errorMessage } from "../api/errors";
import type { CreatedLink } from "../api/client";
import { expiryToISO, noExpiry } from "../lib/expiry";
import { ExpiryField } from "./ExpiryField";

type Props = {
  onCreated: (created: CreatedLink) => void;
};

export function CreateLinkForm({ onCreated }: Props) {
  const [targetUrl, setTargetUrl] = useState("");
  const [slug, setSlug] = useState("");
  const [expiry, setExpiry] = useState(noExpiry);
  const create = useCreateLink();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    create.mutate(
      {
        target_url: targetUrl.trim(),
        slug: slug.trim() || undefined,
        expires_at: expiryToISO(expiry),
      },
      {
        onSuccess: (created) => {
          onCreated(created);
          setTargetUrl("");
          setSlug("");
          setExpiry(noExpiry);
        },
      },
    );
  };

  return (
    <form className="create" onSubmit={submit}>
      <div className="omnibox">
        <input
          className="omnibox-input"
          type="text"
          inputMode="url"
          autoComplete="off"
          spellCheck={false}
          placeholder="https://..."
          aria-label="Ссылка"
          value={targetUrl}
          onChange={(event) => setTargetUrl(event.target.value)}
          autoFocus
          required
        />
        <button className="button primary" type="submit" disabled={create.isPending}>
          {create.isPending ? "..." : "Сократить"}
        </button>
      </div>

      <div className="create-options">
        <label className="slug-field">
          <span className="slug-prefix">{window.location.host}/</span>
          <input
            className="slug-input"
            type="text"
            autoComplete="off"
            spellCheck={false}
            placeholder="случайный"
            aria-label="Адрес"
            maxLength={64}
            value={slug}
            onChange={(event) => setSlug(event.target.value)}
          />
        </label>
        <label className="option" htmlFor="create-expiry">
          <span className="option-label">срок</span>
          <ExpiryField id="create-expiry" value={expiry} onChange={setExpiry} />
        </label>
      </div>

      {create.isError && (
        <p className="form-error" role="alert">
          {errorMessage(create.error)}
        </p>
      )}
    </form>
  );
}

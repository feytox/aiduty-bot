import { useState } from "react";
import type { CreatedLink } from "../api/client";
import { CreateLinkForm } from "../components/CreateLinkForm";
import { CreatedLinkCard } from "../components/CreatedLinkCard";
import { OwnedLinks } from "../components/OwnedLinks";

export function HomePage() {
  const [created, setCreated] = useState<CreatedLink | null>(null);

  return (
    <>
      <section className="intro">
        <h1>Короткие ссылки</h1>
      </section>
      <CreateLinkForm onCreated={setCreated} />
      {created && <CreatedLinkCard created={created} onDismiss={() => setCreated(null)} />}
      <OwnedLinks />
    </>
  );
}

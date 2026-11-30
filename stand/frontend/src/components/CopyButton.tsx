import { useEffect, useState } from "react";

type Props = {
  value: string;
  label?: string;
  className?: string;
};

const resetAfterMs = 1600;

export function CopyButton({ value, label = "копировать", className = "button ghost" }: Props) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), resetAfterMs);
    return () => clearTimeout(timer);
  }, [copied]);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
    } catch {
      window.prompt("Скопируйте вручную", value);
    }
  };

  return (
    <button type="button" className={className} onClick={copy} data-copied={copied}>
      {copied ? "скопировано" : label}
    </button>
  );
}

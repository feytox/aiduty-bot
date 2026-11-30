import { expiryOptions, toLocalInput, type Expiry, type ExpiryPreset } from "../lib/expiry";

type Props = {
  id: string;
  value: Expiry;
  onChange: (value: Expiry) => void;
};

export function ExpiryField({ id, value, onChange }: Props) {
  return (
    <div className="expiry">
      <select
        id={id}
        className="select"
        value={value.preset}
        onChange={(event) => onChange({ ...value, preset: event.target.value as ExpiryPreset })}
      >
        {expiryOptions.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
      {value.preset === "custom" && (
        <input
          type="datetime-local"
          className="input compact"
          aria-label="Дата окончания"
          min={toLocalInput(new Date())}
          value={value.custom}
          onChange={(event) => onChange({ ...value, custom: event.target.value })}
          required
        />
      )}
    </div>
  );
}

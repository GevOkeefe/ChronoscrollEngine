import { useCallback, useEffect, useState } from "react";
import { api, useRequest, type ProviderInfo, type Snapshot } from "../api";

/** Lets the host change the DM's provider and model at any point in the game. */
export function ModelPicker({ snapshot, token, isHost }: {
  snapshot: Snapshot;
  token: string;
  isHost: boolean;
}) {
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const { busy, error, run } = useRequest();
  const { id: sessionId, provider_id, model_id } = snapshot.session;
  const current = JSON.stringify([provider_id, model_id]);

  const refresh = useCallback(
    () =>
      run(async () =>
        setProviders((await api<{ providers: ProviderInfo[] }>("/models", { token })).providers),
      ),
    [run, token],
  );
  useEffect(() => {
    if (isHost) refresh();
  }, [isHost, refresh]);

  if (!isHost) return <span className="model">DM model: {model_id}</span>;

  const choose = (value: string) => {
    const [provider, model] = JSON.parse(value) as [string, string];
    run(() =>
      api(`/session/${sessionId}/model`, {
        token,
        method: "PATCH",
        body: { provider_id: provider, model_id: model },
      }),
    );
  };
  const listed = providers.some(
    (p) => p.id === provider_id && p.models.some((m) => m.id === model_id),
  );

  return (
    <span className="model">
      <label>
        DM model{" "}
        <select value={current} disabled={busy} onChange={(e) => choose(e.target.value)}>
          {!listed && <option value={current}>{model_id} ({provider_id})</option>}
          {providers.map((provider) => (
            <optgroup key={provider.id} label={provider.label}>
              {provider.available ? (
                provider.models.map((model) => (
                  <option key={model.id} value={JSON.stringify([provider.id, model.id])}>
                    {model.label}
                  </option>
                ))
              ) : (
                <option disabled value={provider.id}>{provider.error ?? "Unavailable"}</option>
              )}
            </optgroup>
          ))}
        </select>
      </label>
      <button className="quiet" disabled={busy} onClick={refresh} title="Reload model list">&#8635;</button>
      {error && <span className="error" role="alert">{error}</span>}
    </span>
  );
}

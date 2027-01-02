import { accountStore, api, downloadText, useRequest, type Snapshot } from "../api";
import { ReaderSettings } from "../reader";
import { TurnAlertToggle } from "../useTurnAlert";
import { useConfirm } from "./Confirm";
import { DmPicker } from "./DmPicker";
import { EncounterPicker } from "./EncounterPicker";
import { JournalSwitch } from "./Journal";
import { Modal } from "./Modal";
import { ModelPicker } from "./ModelPicker";
import { ReplyLengthPicker } from "./ReplyLengthPicker";
import { TokenMeter } from "./TokenMeter";
import { TurnTimerPicker } from "./TurnTimerPicker";

/** Everything that is set now and then: who and what the DM is, this browser, and the game. */
export function Settings({ snapshot, token, playerId, disabled, alerts, onAlerts, onClose }: {
  snapshot: Snapshot;
  token: string;
  playerId: string;
  disabled: boolean;
  alerts: boolean;
  onAlerts: (on: boolean) => void;
  onClose: () => void;
}) {
  const { busy, error, run } = useRequest();
  const { confirm, dialog } = useConfirm();
  const { id, dm_player_id: dmId } = snapshot.session;
  const me = snapshot.players.find((p) => p.id === playerId);
  const isHost = Boolean(me?.is_host);
  const parts = { snapshot, token, isHost };

  const exportStory = () => run(async () => {
    const story = await api<{ filename: string; markdown: string }>(`/session/${id}/export`, { token });
    downloadText(story.filename, story.markdown);
  });
  const newCode = async () => {
    if (!(await confirm(
      "Make a new join code? The old one stops working. Players already in stay.", "New code",
    ))) return;
    run(() => api(`/session/${id}/join-code`, { token, method: "POST" }));
  };

  return (
    <>
      <Modal label="Settings" className="settings" onClose={onClose}>
        <div className="settings-bar">
          <h2>Settings</h2>
          <button className="quiet" onClick={onClose}>Close</button>
        </div>
        {error && <p className="error" role="alert">{error}</p>}

        <section aria-label="Dungeon Master">
          <h3>Dungeon Master</h3>
          {!isHost && !dmId && <span className="model">Dungeon Master: AI</span>}
          <DmPicker {...parts} />
          {/* None of these matter while a person runs the game. */}
          {!dmId && <ModelPicker {...parts} />}
          {!dmId && <ReplyLengthPicker {...parts} />}
          {!dmId && <EncounterPicker {...parts} />}
          {!dmId && isHost && <JournalSwitch snapshot={snapshot} token={token} disabled={disabled} />}
          {isHost && <TokenMeter snapshot={snapshot} />}
        </section>

        <section aria-label="This browser">
          <h3>This browser</h3>
          <ReaderSettings />
          <div className="row"><TurnAlertToggle enabled={alerts} onChange={onAlerts} /></div>
        </section>

        <section aria-label="Game">
          <h3>Game</h3>
          <TurnTimerPicker {...parts} />
          <div className="row">
            <button className="quiet" disabled={busy} onClick={exportStory}
              title="The whole story with its dice, as a Markdown file. No chat or whispers.">
              Export story
            </button>
            {isHost && (
              <button className="quiet" disabled={busy || disabled} onClick={newCode}
                title="Replaces the join code; the old one stops working">
                New code
              </button>
            )}
            {me && !me.linked && accountStore.read() && (
              <button className="quiet" disabled={busy || disabled}
                onClick={() => run(() => api("/account/claim", { token, method: "POST" }))}>
                Save to my account
              </button>
            )}
          </div>
        </section>
      </Modal>
      {dialog}
    </>
  );
}

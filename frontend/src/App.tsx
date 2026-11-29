import { useCallback, useEffect, useState } from "react";
import { api, useRequest, type Joined, type Rules, type Seat } from "./api";
import { ActionBar, NarrativeLog } from "./components/Adventure";
import { CharacterSheet } from "./components/CharacterSheet";
import { CharacterCreator } from "./components/CharacterCreator";
import { LevelUp } from "./components/LevelUp";
import { Lobby } from "./components/Lobby";
import { LootPanel } from "./components/LootPanel";
import { Notifications, noticesFor } from "./components/Notifications";
import { Reference, type Lookup } from "./components/Reference";
import { DiceRoller, Encounter, ModelPicker, Party, RestPanel } from "./components/Sidebar";
import { useGameSocket } from "./useGameSocket";

const SEAT_KEY = "chronoscroll.seat";

// sessionStorage keeps each tab's seat separate; localStorage allows resuming later.
function readSeat(store: Storage): Seat | null {
  try {
    return JSON.parse(store.getItem(SEAT_KEY) ?? "null");
  } catch {
    return null;
  }
}

export function App() {
  const [seat, setSeat] = useState<Seat | null>(() => readSeat(sessionStorage));

  const enter = (next: Seat) => {
    sessionStorage.setItem(SEAT_KEY, JSON.stringify(next));
    localStorage.setItem(SEAT_KEY, JSON.stringify(next));
    setSeat(next);
  };
  const leave = () => {
    sessionStorage.removeItem(SEAT_KEY);
    setSeat(null);
  };
  const joined = (result: Joined) =>
    enter({
      token: result.token,
      playerId: result.player_id,
      sessionId: result.state.session.id,
      title: result.state.session.title,
    });

  if (!seat) {
    return <Lobby saved={readSeat(localStorage)} onResume={enter} onJoined={joined} />;
  }
  return <Game key={seat.token} seat={seat} onLeave={leave} />;
}

function Game({ seat, onLeave }: { seat: Seat; onLeave: () => void }) {
  const game = useGameSocket(seat.sessionId, seat.token);
  const [rules, setRules] = useState<Rules | null>(null);
  const { busy, error, run } = useRequest();
  const [lookup, setLookup] = useState<Lookup | null>(null);
  const closeLookup = useCallback(() => setLookup(null), []);

  useEffect(() => {
    run(async () => setRules(await api<Rules>("/rules")));
  }, [run]);

  if (game.status === "unauthorized" || game.status === "removed") {
    return (
      <main className="centered panel">
        <p>
          {game.status === "removed"
            ? "The host removed you from this game."
            : "This seat is no longer valid."}
        </p>
        <button onClick={onLeave}>Back to the lobby</button>
      </main>
    );
  }
  const { snapshot } = game;
  if (!snapshot || !rules) {
    return <main className="centered">{error ?? "Unrolling the chronoscroll…"}</main>;
  }

  const me = snapshot.players.find((p) => p.id === seat.playerId);
  const mine = snapshot.characters.find((c) => c.player_id === seat.playerId);
  const isHost = Boolean(me?.is_host);
  const offline = game.status !== "open";

  return (
    <div className="game">
      <header>
        <h1>{snapshot.session.title}</h1>
        <span className="join-code" title="Share this code so others can join">
          Join code <strong>{snapshot.session.join_code}</strong>
        </span>
        <ModelPicker snapshot={snapshot} token={seat.token} isHost={isHost} />
        <span className={`status ${game.status}`} role="status">
          {offline ? "Reconnecting…" : "Connected"}
        </span>
        <button className="quiet" onClick={() => setLookup({ section: "rules" })}>
          Rulebook
        </button>
        <button className="quiet" onClick={onLeave}>Leave</button>
      </header>
      {lookup && <Reference start={lookup} onClose={closeLookup} />}
      {error && <p className="error" role="alert">{error}</p>}
      {mine && <Notifications notices={noticesFor(snapshot, mine.id)} />}
      {mine?.level_up && (
        <div className="level-up-area">
          <LevelUp
            key={mine.level}
            character={mine}
            rules={rules}
            token={seat.token}
            disabled={offline || snapshot.encounter.enemies.some((e) => e.hp > 0)}
          />
        </div>
      )}
      {mine?.status === "dead" && (
        <p className="error">
          {mine.name} has died. A cleric may still revive them, or you can{" "}
          <button
            className="quiet"
            disabled={busy || offline}
            onClick={() => {
              if (!window.confirm(`Lay ${mine.name} to rest and create a new character?`)) return;
              run(() => api("/character/retire", { token: seat.token, method: "POST" }));
            }}
          >
            create a new character
          </button>
        </p>
      )}
      {!mine ? (
        <div className="creator-scroll">
          <CharacterCreator rules={rules} token={seat.token} />
        </div>
      ) : (
        <div className="columns">
          <CharacterSheet character={mine} rules={rules} />
          <main className="story">
            <NarrativeLog snapshot={snapshot} activeTurn={game.activeTurn} />
            {game.failure && (
              <p className="error" role="alert">The turn failed: {game.failure}</p>
            )}
            <ActionBar
              seat={seat}
              rules={rules}
              snapshot={snapshot}
              character={mine}
              dmBusy={Boolean(game.activeTurn)}
              offline={offline}
            />
          </main>
          <aside>
            <Party
              snapshot={snapshot}
              online={game.online}
              token={seat.token}
              isHost={isHost}
              disabled={offline}
            />
            <RestPanel
              snapshot={snapshot}
              token={seat.token}
              character={mine}
              isHost={isHost}
              disabled={offline || Boolean(game.activeTurn)}
            />
            <Encounter
              snapshot={snapshot}
              token={seat.token}
              character={mine}
              isHost={isHost}
              disabled={offline || Boolean(game.activeTurn)}
              onLookUp={(monster) => setLookup({ section: "monsters", key: monster })}
            />
            <LootPanel
              snapshot={snapshot}
              token={seat.token}
              character={mine}
              disabled={offline || Boolean(game.activeTurn)}
            />
            <DiceRoller token={seat.token} />
          </aside>
        </div>
      )}
    </div>
  );
}

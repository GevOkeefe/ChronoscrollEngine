import { useCallback, useEffect, useState, type ReactNode } from "react";
import {
  activeTurnId, api, seatStore, useRequest, type Joined, type Rules, type Seat,
} from "./api";
import { useEarlierTurns } from "./useEarlierTurns";
import { Whispers } from "./components/Whispers";
import {
  turnAlertPreference, useNudgeAlert, useQuestionAlert, useTurnAlert,
} from "./useTurnAlert";
import { Journal } from "./components/Journal";
import { Settings } from "./components/Settings";
import { PlaceLine } from "./components/PlaceLine";
import { Places } from "./components/Places";
import { ActionBar, NarrativeLog, type Shortcut } from "./components/Adventure";
import { Ask } from "./components/Ask";
import { CharacterSheet } from "./components/CharacterSheet";
import { CharacterCreator } from "./components/CharacterCreator";
import { Chat } from "./components/Chat";
import { useConfirm } from "./components/Confirm";
import { CombatStrip } from "./components/CombatStrip";
import { Companions } from "./components/Companions";
import { FeatureChoices } from "./components/FeatureChoices";
import { Swaps } from "./components/Swaps";
import { LevelUp } from "./components/LevelUp";
import { Lobby } from "./components/Lobby";
import { LootPanel } from "./components/LootPanel";
import { DmPanel } from "./components/DmPanel";
import { Notifications, dmNoticesFor, noticesFor } from "./components/Notifications";
import { Reference, type Lookup } from "./components/Reference";
import {
  DiceRoller, Encounter, Party, RestPanel,
} from "./components/Sidebar";
import { useGameSocket } from "./useGameSocket";

const SEAT_KEY = "chronoscroll.seat";
const LOOPBACK = new Set(["localhost", "127.0.0.1", "::1", "[::1]"]);

// sessionStorage keeps each tab's seat separate; seatStore (localStorage) lists the games
// this browser can resume later.
function readTabSeat(): Seat | null {
  try {
    return JSON.parse(sessionStorage.getItem(SEAT_KEY) ?? "null");
  } catch {
    return null;
  }
}

export function App() {
  const [seat, setSeat] = useState<Seat | null>(readTabSeat);
  const [recent, setRecent] = useState<Seat[]>(() => seatStore.list());

  const enter = (next: Seat) => {
    sessionStorage.setItem(SEAT_KEY, JSON.stringify(next));
    seatStore.remember(next);
    setSeat(next);
  };
  const forget = (gone: Seat) => {
    seatStore.forget(gone.sessionId);
    setRecent(seatStore.list());
  };
  // `forget` is for a seat the server no longer accepts: keeping it would only mislead.
  const leave = (forgetSeat = false) => {
    sessionStorage.removeItem(SEAT_KEY);
    if (forgetSeat && seat) seatStore.forget(seat.sessionId);
    setRecent(seatStore.list());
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
    return <Lobby recent={recent} onResume={enter} onForget={forget} onJoined={joined} />;
  }
  return <Game key={seat.token} seat={seat} onLeave={leave} />;
}

function Game({ seat, onLeave }: { seat: Seat; onLeave: (forget?: boolean) => void }) {
  const game = useGameSocket(seat.sessionId, seat.token);
  const [rules, setRules] = useState<Rules | null>(null);
  const { busy, error, run } = useRequest();
  const [lookup, setLookup] = useState<Lookup | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const closeLookup = useCallback(() => setLookup(null), []);
  const [makingCharacter, setMakingCharacter] = useState(false);
  // Narrow screens show one column at a time.
  const [view, setView] = useState<"story" | "sheet" | "party">("story");
  // "Cast", "Attack" and "Use" on the sheet fill in the action bar.
  const [shortcut, setShortcut] = useState<Shortcut | null>(null);
  const [alerts, setAlerts] = useState(turnAlertPreference.read);
  const [copied, setCopied] = useState<"code" | "link" | null>(null);
  const history = useEarlierTurns(seat, game.snapshot);
  useNudgeAlert(game.nudge, alerts);
  const early = game.snapshot;
  useTurnAlert(
    early ? activeTurnId(early) : null,
    early?.characters.find((c) => c.player_id === seat.playerId)?.id,
    alerts,
  );
  const asksMe = game.question?.player_id === seat.playerId ? game.question.id : null;
  useQuestionAlert(asksMe ? game.question!.title : null, alerts);
  // On a narrow screen a question must not stay out of sight on another view.
  useEffect(() => {
    if (asksMe) setView("story");
  }, [asksMe]);
  const { confirm, dialog } = useConfirm();
  // On a narrow screen the chat is on the Party view; count what arrived while away.
  const [chatSeen, setChatSeen] = useState<number | null>(null);
  const chat = game.snapshot?.chat ?? [];
  const latestChat = chat.length ? chat[chat.length - 1].id : 0;
  useEffect(() => {
    if (game.snapshot && (chatSeen === null || view === "party")) setChatSeen(latestChat);
  }, [game.snapshot, chatSeen, view, latestChat]);
  const unreadChat = chatSeen === null
    ? 0
    : chat.filter((m) => m.id > chatSeen && m.player_id !== seat.playerId).length;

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
        <button onClick={() => onLeave(true)}>Back to the lobby</button>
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
  // The answer may have finished by the time this lands; that is fine.
  const stopTurn = isHost
    ? () => { api(`/session/${seat.sessionId}/turn/cancel`, { token: seat.token, method: "POST" }).catch(() => undefined); }
    : undefined;
  const offline = game.status !== "open";
  const dmId = snapshot.session.dm_player_id;
  const lookUpMonster = (monster: string) => setLookup({ section: "monsters", key: monster });
  const fighting = snapshot.encounter.enemies.some((e) => e.hp > 0);
  // The way out of a fight moves up the side column while one is on.
  const encounterPanel = mine && (
    <Encounter
      snapshot={snapshot}
      token={seat.token}
      character={mine}
      isHost={isHost}
      disabled={offline || Boolean(game.activeTurn)}
      onLookUp={lookUpMonster}
    />
  );
  const isDm = dmId === seat.playerId;
  const ask = game.question && (
    <Ask question={game.question} sessionId={seat.sessionId} token={seat.token}
      playerId={seat.playerId} isHost={isHost} />
  );
  const placeLine = (
    <PlaceLine snapshot={snapshot} token={seat.token} playerId={seat.playerId}
      isHost={isHost} disabled={offline} />
  );
  const placesPanel = (
    <Places snapshot={snapshot} token={seat.token} playerId={seat.playerId} character={mine}
      isHost={isHost} disabled={offline || Boolean(game.activeTurn)} />
  );
  const turnOf = activeTurnId(snapshot);
  const turnPlayer = snapshot.characters.find((c) => c.id === turnOf)?.player_id;
  const nudgeTurn = mine && turnPlayer && turnPlayer !== seat.playerId && !offline
    ? () => run(() => api(`/session/${snapshot.session.id}/combat/nudge`, {
      token: seat.token, method: "POST",
    }))
    : undefined;
  const notices = [
    ...(game.nudge && mine && turnOf === mine.id ? [{
      id: "nudge", text: `${game.nudge.from} nudges you: the party is waiting.`,
      panel: "Your action",
    }] : []),
    ...(mine ? noticesFor(snapshot, mine.id) : []),
    ...(isDm ? dmNoticesFor(snapshot) : []),
  ];
  const dmPanel = isDm && (
    <DmPanel snapshot={snapshot} rules={rules} token={seat.token} onLookUp={lookUpMonster} />
  );

  return (
    <div className="game">
      <header>
        <h1><img src="/favicon.svg" alt="" />{snapshot.session.title}</h1>
        <span className="join-code" title="Share this code so others can join">
          Join code <strong>{snapshot.session.join_code}</strong>
        </span>
        <button
          className="quiet"
          aria-label="Copy the join code"
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(snapshot.session.join_code);
              setCopied("code");
              setTimeout(() => setCopied(null), 1500);
            } catch {
              // Plain-HTTP pages may not offer the clipboard; the code is on screen to read.
            }
          }}
        >
          {copied === "code" ? "Copied" : "Copy"}
        </button>
        {/* A link made from "localhost" would mean nothing on a friend's computer. */}
        {!LOOPBACK.has(window.location.hostname) && (
          <button
            className="quiet"
            aria-label="Copy an invite link"
            title="A link that opens the lobby with the join code filled in"
            onClick={async () => {
              const link = `${window.location.origin}/?code=${snapshot.session.join_code}`;
              try {
                await navigator.clipboard.writeText(link);
                setCopied("link");
                setTimeout(() => setCopied(null), 1500);
              } catch {
                // Plain-HTTP pages may not offer the clipboard; the code is on screen to read.
              }
            }}
          >
            {copied === "link" ? "Copied" : "Invite link"}
          </button>
        )}
        <span className={`status ${game.status}`} role="status">
          {offline ? "Reconnecting…" : "Connected"}
        </span>
        <button className="quiet" onClick={() => setLookup({ section: "rules" })}>
          Rulebook
        </button>
        <button className="quiet" aria-haspopup="dialog" onClick={() => setSettingsOpen(true)}>
          Settings
        </button>
        <button
          className="quiet"
          onClick={async () => {
            const question = "Leave this game screen? Your seat is kept; use Resume to return.";
            if (await confirm(question, "Leave")) onLeave();
          }}
        >
          Leave
        </button>
      </header>
      {lookup && <Reference start={lookup} onClose={closeLookup} />}
      {settingsOpen && (
        <Settings
          snapshot={snapshot} token={seat.token} playerId={seat.playerId} disabled={offline}
          alerts={alerts}
          onAlerts={(on) => { turnAlertPreference.write(on); setAlerts(on); }}
          onClose={() => setSettingsOpen(false)}
        />
      )}
      {dialog}
      {error && <p className="error" role="alert">{error}</p>}
      {(mine || isDm) && (
        <Notifications
          notices={notices}
          onShow={(panel) => setView(
            panel === "Your action" || panel === "Level up"
              || panel === "Choose your features" ? "story" : "party",
          )}
        />
      )}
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
      {Boolean(mine?.choices?.length) && mine && (
        <div className="level-up-area">
          <FeatureChoices
            character={mine}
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
            onClick={async () => {
              const question = `Lay ${mine.name} to rest and create a new character?`;
              if (!(await confirm(question, "Lay to rest"))) return;
              run(() => api("/character/retire", { token: seat.token, method: "POST" }));
            }}
          >
            create a new character
          </button>
        </p>
      )}
      {!mine && isDm && !makingCharacter ? (
        // A Dungeon Master needs no character of their own.
        <div className="columns">
          <aside>{dmPanel}</aside>
          <main className="story">
            {placeLine}
            <NarrativeLog snapshot={snapshot} activeTurn={game.activeTurn} onStop={stopTurn} history={history} />
            {ask}
          </main>
          <aside>
            <Party
              snapshot={snapshot}
              online={game.online}
              token={seat.token}
              isHost={isHost}
              disabled={offline}
            />
            <Chat
              snapshot={snapshot}
              token={seat.token}
              playerId={seat.playerId}
              disabled={offline}
            />
            <Whispers snapshot={snapshot} whispers={game.whispers} token={seat.token}
              playerId={seat.playerId} disabled={offline} />
            {placesPanel}
            <Journal snapshot={snapshot} token={seat.token} isHost={isHost} disabled={offline} />
          </aside>
        </div>
      ) : !mine ? (
        <div className="creator-scroll">
          {isDm && (
            <button className="quiet" onClick={() => setMakingCharacter(false)}>
              Back to the DM table
            </button>
          )}
          <Chat snapshot={snapshot} token={seat.token} playerId={seat.playerId} disabled={offline} />
          <Whispers snapshot={snapshot} whispers={game.whispers} token={seat.token}
            playerId={seat.playerId} disabled={offline} />
          <CharacterCreator rules={rules} token={seat.token} />
        </div>
      ) : (
        <div className="columns" data-view={view}>
          <nav className="view-switch" aria-label="Show">
            {(["story", "sheet", "party"] as const).map((v) => (
              <button key={v} aria-pressed={view === v} onClick={() => setView(v)}>
                {v === "sheet" ? "Character" : v === "story" ? "Story" : "Party"}
                {v === "party" && unreadChat > 0 && view !== "party" && (
                  <span className="badge" aria-label={`${unreadChat} new chat messages`}>
                    {unreadChat}
                  </span>
                )}
              </button>
            ))}
          </nav>
          <CharacterSheet
            character={mine}
            rules={rules}
            activeSpells={snapshot.spells}
            afflictions={snapshot.encounter.afflictions}
            sneaking={mine.id in (snapshot.encounter.stealth ?? {})}
            swaps={(
              <Swaps
                character={mine}
                rules={rules}
                token={seat.token}
                disabled={offline || snapshot.encounter.enemies.some((e) => e.hp > 0)}
              />
            )}
            onStopSpell={offline ? undefined : () => run(() =>
              api(`/session/${seat.sessionId}/concentration`, {
                token: seat.token, method: "DELETE",
              }))}
            onReaction={offline ? undefined : (reaction, mode) => run(() =>
              api("/character/reactions", {
                token: seat.token, method: "PATCH", body: { reaction, mode },
              }))}
            play={{
              characters: snapshot.characters,
              enemies: snapshot.encounter.enemies.filter((e) => e.hp > 0),
              // In a fight, abilities wait for your turn like everything else.
              disabled: offline || busy || mine.status !== "ok" || Boolean(game.activeTurn)
                || (activeTurnId(snapshot) ?? mine.id) !== mine.id,
              onUse: (use) => run(() => api("/character/abilities", {
                token: seat.token, body: use,
              })),
            }}
            onShortcut={offline || mine.status === "dead" ? undefined : (next) => {
              setShortcut({ ...next, n: (shortcut?.n ?? 0) + 1 });
              setView("story"); // on a narrow screen, show the action bar
            }}
            onWear={offline || busy || mine.status !== "ok"
              || (activeTurnId(snapshot) ?? mine.id) !== mine.id ? undefined : (item_id, worn) => {
                run(() => api("/character/items/wear", {
                  token: seat.token, body: { item_id, worn },
                }));
              }}
            onCopy={offline || busy || mine.status !== "ok" ? undefined : (item_id) => {
              run(() => api("/character/items/copy", { token: seat.token, body: { item_id } }));
            }}
            onDrop={offline || mine.status !== "ok" ? undefined : (item_id, quantity) => {
              run(() => api("/character/items/drop", {
                token: seat.token, body: { item_id, quantity },
              }));
            }}
          />
          <main className="story">
            {placeLine}
            <NarrativeLog snapshot={snapshot} activeTurn={game.activeTurn} onStop={stopTurn} history={history} />
            {game.failure && (
              <p className="error" role="alert">
                The turn failed: {game.failure} Your action is still in the box: press Send to try again.
              </p>
            )}
            <CombatStrip snapshot={snapshot} clock={game.clock} onNudge={nudgeTurn} />
            {ask}
            {/* Out of the way while a question waits; what was typed stays. */}
            <div className="act-here" hidden={Boolean(asksMe)}><ActionBar
              seat={seat}
              rules={rules}
              snapshot={snapshot}
              character={mine}
              dmBusy={Boolean(game.activeTurn)}
              offline={offline}
              shortcut={shortcut}
            /></div>
          </main>
          <aside>
            {dmPanel}
            <Party
              snapshot={snapshot}
              online={game.online}
              token={seat.token}
              isHost={isHost}
              disabled={offline}
            />
            {fighting && encounterPanel}
            <Chat
              snapshot={snapshot}
              token={seat.token}
              playerId={seat.playerId}
              disabled={offline}
            />
            <Whispers snapshot={snapshot} whispers={game.whispers} token={seat.token}
              playerId={seat.playerId} disabled={offline} />
            <Companions
              snapshot={snapshot}
              rules={rules}
              token={seat.token}
              character={mine}
              isHost={isHost}
              disabled={offline || Boolean(game.activeTurn)}
              onLookUp={lookUpMonster}
            />
            {!fighting && encounterPanel}
            <Fold title="Rest" folded={fighting}>
              <RestPanel
                snapshot={snapshot}
                token={seat.token}
                character={mine}
                isHost={isHost}
                disabled={offline || Boolean(game.activeTurn)}
              />
            </Fold>
            {Boolean(snapshot.places?.length) && (
              <Fold title="Known places" folded={fighting}>{placesPanel}</Fold>
            )}
            <Fold title="Loot" folded={fighting}>
              <LootPanel
                snapshot={snapshot}
                token={seat.token}
                character={mine}
                disabled={offline || Boolean(game.activeTurn)}
              />
            </Fold>
            <Journal snapshot={snapshot} token={seat.token} isHost={isHost} disabled={offline} />
            <DiceRoller token={seat.token} sessionId={seat.sessionId} />
          </aside>
        </div>
      )}
    </div>
  );
}

/** During a fight the panels that cannot be used then fold away; outside one they show as usual. */
function Fold({ title, folded, children }: {
  title: string;
  folded: boolean;
  children: ReactNode;
}) {
  if (!folded) return <>{children}</>;
  return (
    <details className="fold">
      <summary>{title} (not during a fight)</summary>
      {children}
    </details>
  );
}

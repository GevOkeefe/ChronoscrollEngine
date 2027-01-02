import type { Enemy } from "../api";

/** Whether the party can see a creature. Nothing is said about those in plain sight. */
export function Sight({ enemy }: { enemy: Enemy }) {
  if (enemy.hp <= 0) return null;
  if (enemy.out_of_sight) {
    return (
      <small title="Nothing reaches it until somebody finds it, or it attacks">
        {" "}out of sight
      </small>
    );
  }
  return enemy.invisible
    ? <small title="Attacks on it have disadvantage until it attacks">{" "}invisible</small>
    : null;
}

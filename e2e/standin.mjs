// A model server that speaks the OpenAI format, streams, and always tells the same tale.
import { createServer } from "node:http";

const TALES = [
  "Rain drums on the chapel roof while Mira Vale lights a second candle and counts the doors.",
  "A ferry bell sounds across the marsh. Old Tom refuses to look at the water, and nobody asks why.",
  "Behind the altar a stair winds down. Cold air rises from it, smelling of iron and river mud.",
  "Someone has chalked numbers on the flagstones; the last of them is still wet to the touch.",
  "The candle gutters. For a moment every shadow in the nave leans the same way, then straightens.",
  "Far below, a chain is drawn slowly over stone, link by link, and stops when you hold your breath.",
];
const JOURNAL = {
  summary: "Mira Vale asked the party to open the crypt under the drowned chapel, and they agreed.",
  people: [
    { name: "Mira Vale", note: "Keeper of the chapel, who knows more than she says" },
    { name: "Old Tom", note: "Ferryman who will not cross after dark" },
  ],
  places: [{ name: "The drowned chapel", note: "Half under water; its bell still rings" }],
  quests: [{ name: "Open the lower crypt", note: "Needs the bronze key", done: false }],
};
// Where the party is, for a player who says so. Any other answer is unusable, so nothing changes.
const PLACES = [
  { place: "the Gilded Flagon", kind: "settlement" },
  { place: "the Old Mine beyond the Crooked River", kind: "underground" },
];
const placeIn = (question) => {
  const words = question.slice(question.lastIndexOf("(player's words)")).split("Narration:")[0];
  return PLACES.find(({ place }) => words.includes(place)) ?? {};
};
const usage = { prompt_tokens: 900, completion_tokens: 60 };
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
let told = 0;

createServer(async (request, response) => {
  const json = (data) => {
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(JSON.stringify(data));
  };
  if (request.method === "GET") return json({ data: [{ id: "stand-in" }] });
  let body = "";
  for await (const piece of request) body += piece;
  const asked = JSON.parse(body);
  const schema = asked.response_format?.json_schema?.schema?.properties;
  if (schema) {
    const content = JSON.stringify("summary" in schema ? JOURNAL
      : "kind" in schema && "place" in schema ? placeIn(asked.messages.at(-1).content)
        : { entries: [] });
    return json({ choices: [{ message: { content }, finish_reason: "stop" }], usage });
  }
  const text = TALES[told++ % TALES.length];
  if (!asked.stream) return json({ choices: [{ message: { content: text }, finish_reason: "stop" }], usage });

  // An action that asks for patience gets a reply slow enough to be stopped.
  const slow = asked.messages.at(-1).content.includes("wait patiently");
  let gone = false;
  response.on("close", () => { gone = true; });
  response.writeHead(200, { "Content-Type": "text/event-stream" });
  const send = (data) => response.write(`data: ${JSON.stringify(data)}\n\n`);
  for (const word of text.split(" ")) {
    if (gone) return;
    send({ choices: [{ delta: { content: `${word} ` }, finish_reason: null }] });
    await sleep(slow ? 1000 : 80);
  }
  send({ choices: [{ delta: {}, finish_reason: "stop" }], usage });
  response.end("data: [DONE]\n\n");
}).listen(Number(process.env.STANDIN_PORT), "127.0.0.1");

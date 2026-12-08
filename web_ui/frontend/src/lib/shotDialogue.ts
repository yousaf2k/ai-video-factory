/**
 * Dialogue of a shot's MiniMax H3 video prompt.
 *
 * H3 speaks what sits inside `<d>…</d>` blocks, each introduced by a speech
 * cue that names its speaker with a stable id:
 *
 *   `Mula Jutt, a low gravelly voice (S2) says: <d>[Urdu] There it is.</d>`
 *
 * These helpers list the blocks of a prompt as `Speaker : line` entries for
 * the shot card's dialogue box, trace the `(S2)` of a block back to a
 * character of the story cast, and write edited lines back into the prompt.
 * Parsing is deliberately forgiving — planners also write the id after the
 * block, drop it altogether or stage the speaker by name — and a speaker that
 * cannot be traced keeps a neutral label rather than a guessed name.
 */
import type { Character, DialogueLine } from "@/types";

export interface ShotDialogueContext {
  /** Story cast — a character's `voice_type` is copied into every shot it speaks in */
  cast?: Character[];
  /** Character names listed on the shot */
  shotCharacters?: string[];
  /** Scripted lines of the shot's scene, `{speaker, line}` in playing order */
  scripted?: DialogueLine[];
}

export interface ShotDialogueLine {
  /** Position of the block among the prompt's `<d>` blocks */
  index: number;
  /** Offsets of the block in the prompt */
  start: number;
  end: number;
  /** Display label: a character name, or a neutral fallback */
  speaker: string;
  /** The `(S1)` id found for the block, null when there is none */
  speakerId: string | null;
  /** Leading `[Urdu]` tag of the block, kept out of `text` */
  languageTag: string;
  /** Spoken words */
  text: string;
}

export interface DialogueEditResult {
  prompt: string;
  /** Blocks whose spoken words changed */
  updated: number;
  /** Blocks deleted because their line was removed from the box */
  removed: number;
  /** Lines typed into the box that match no block — they are not saved */
  added: number;
}

interface BlockSpan {
  start: number;
  end: number;
  inner: string;
}

interface SpeakerCandidate {
  name: string;
  /** How the name can be spelled: "Dawa Farosh (Medicine-Seller)" is also "Dawa Farosh" or "Medicine-Seller" */
  keys: string[];
  voice?: string;
  /** Words that stand in for the name when it is used on its own: "Rin" for "Rin Akatsuki" */
  shortWords: string[];
}

interface EditedLine {
  label: string;
  text: string;
}

const DIALOGUE_BLOCK_RE = /<d>([\s\S]*?)<\/d>/gi;
const SPEAKER_ID_RE = /\(S\d+\)/g;
const LANGUAGE_TAG_RE = /^\s*(\[[^\]\n]{1,40}\])\s*/;
const LANGUAGE_TAG_ONLY_RE = /^\[[^\]\n]{1,40}\]/;
const SUBJECT_DEF_RE = /^[ \t]*<Subject\s+(\d+)>\s*[:—–-]\s*(.+)$/gm;
// A speech cue ends at a sentence end — Latin, Devanagari and Urdu full
// stops, the Urdu question mark — or at a line break
const SENTENCE_END_RE = /[.!?।۔؟]+["'”’)\]]*(?=\s|$)|\r?\n/g;
const WORD_RE = new RegExp("[\\p{L}\\p{M}\\p{N}]+", "gu");
// How far back the first block's speech cue may reach
const CUE_LOOKBACK = 240;
const SPEECH_VERBS = new Set(
  ("says said asks asked whispers whispered shouts shouted cries called calls replies replied " +
    "answers answered speaks spoke murmurs muttered mutters adds added continues breathes gasps " +
    "pleads taunts snaps growls hisses roars announces states tells told begs urges warns warned " +
    "orders commands moans sobs chuckles laughs sighs yells screams blurts recites mumbles rasps " +
    "grunts intones").split(" "),
);

interface Token {
  word: string;
  at: number;
}

const tokenize = (text: string): Token[] =>
  [...text.matchAll(WORD_RE)].map((m) => ({ word: m[0].toLowerCase(), at: m.index! }));

/** Whether a token is written with a leading capital — true for scripts that have none */
const capitalized = (text: string, token: Token) => {
  const first = text[token.at];
  return first === first.toUpperCase();
};

// Comparison key for spoken text and names: lowercased letters, marks and
// digits only, so a line still matches after a curly quote or a changed comma
// (mirrors the backend's normalize_speech)
const normKey = (text: string) =>
  tokenize(text)
    .map((t) => t.word)
    .join(" ");

const spells = (tokens: Token[], at: number, words: string[]) =>
  words.every((word, k) => tokens[at + k]?.word === word);

/** Index of the first run of tokens spelling `phrase`, -1 when absent */
function phraseAt(tokens: Token[], phrase: string): number {
  const words = phrase.split(" ").filter(Boolean);
  for (let i = 0; i + words.length <= tokens.length; i++) {
    if (spells(tokens, i, words)) return i;
  }
  return -1;
}

/** Index of the last run of tokens spelling `phrase`, -1 when absent */
function phraseLast(tokens: Token[], phrase: string): number {
  const words = phrase.split(" ").filter(Boolean);
  for (let i = tokens.length - words.length; i >= 0; i--) {
    if (spells(tokens, i, words)) return i;
  }
  return -1;
}

// Words of a longer name that cannot stand in for it: roles and titles a
// prompt uses as common nouns ("the guard says", "a young voice")
const GENERIC_NAME_WORDS = new Set(
  ("the a an of in on at to old new young teen little big small voice voices over speaker off " +
    "screen unseen unknown dark white black shadow man woman boy girl male female person people " +
    "figure mother father mom dad son daughter brother sister kid child children elder baby master " +
    "inspector commissioner sardar munshi captain guard minister king queen doctor teacher " +
    "professor detective officer sir mr mrs ms lady lord miss").split(" "),
);

/** Just past the last sentence end before `pos` */
function sentenceStart(text: string, pos: number): number {
  let start = 0;
  for (const match of text.slice(0, pos).matchAll(SENTENCE_END_RE)) {
    start = match.index! + match[0].length;
  }
  return start;
}

/** At the first sentence end after `pos`, or the end of the text */
function sentenceEnd(text: string, pos: number): number {
  for (const match of text.slice(pos).matchAll(SENTENCE_END_RE)) {
    return pos + match.index!;
  }
  return text.length;
}

const dialogueBlocks = (prompt: string): BlockSpan[] =>
  [...prompt.matchAll(DIALOGUE_BLOCK_RE)].map((m) => ({
    start: m.index!,
    end: m.index! + m[0].length,
    inner: m[1],
  }));

const inside = (blocks: BlockSpan[], pos: number) =>
  blocks.some((b) => pos >= b.start && pos < b.end);

/** Character name at the head of a subject definition line, "" when it is a description */
function subjectName(definition: string): string {
  const head = definition.split(/,|;|—|–|\s-\s|\s+(?:is|are|was)\s+/)[0].trim();
  const words = normKey(head).split(" ").filter(Boolean);
  // "<Subject 2>: a wiry boy in his late teens, round glasses" describes the
  // subject instead of naming him
  const description =
    /^(?:a|an)\b/i.test(head) || words.length > 4 || words.slice(1).some((w) => GENERIC_NAME_WORDS.has(w));
  return head.length <= 40 && words.length > 0 && !description ? head : "";
}

/** The subjects an r2v prompt defines, by number: 2 → "Chotu" for "<Subject 2>: Chotu, a boy" */
function subjectDefinitions(prompt: string): Map<number, string> {
  const subjects = new Map<number, string>();
  for (const match of prompt.matchAll(SUBJECT_DEF_RE)) {
    const name = subjectName(match[2]);
    if (name && name.toLowerCase() !== "none") subjects.set(Number(match[1]), name);
  }
  return subjects;
}

function speakerCandidates(
  prompt: string,
  subjects: Map<number, string>,
  context: ShotDialogueContext,
): SpeakerCandidate[] {
  const out: SpeakerCandidate[] = [];
  const add = (name: string | null | undefined, voice?: string | null) => {
    const keys = nameKeys(name ?? "");
    if (!keys.length) return;
    const known = out.find((c) => c.keys.some((k) => keys.includes(k)));
    if (known) {
      // The same character under another spelling keeps the name it was first listed with
      known.keys.push(...keys.filter((k) => !known.keys.includes(k)));
      known.voice ??= voice ? normKey(voice) : undefined;
      return;
    }
    out.push({
      name: (name ?? "").trim(),
      keys,
      voice: voice ? normKey(voice) : undefined,
      shortWords: [],
    });
  };
  (context.cast ?? []).forEach((c) => add(c.name, c.voice_type));
  (context.shotCharacters ?? []).forEach((name) => add(name));
  // r2v prompts name their subjects themselves, often translated: "कुआँ" is "The Well"
  subjects.forEach((name) => add(name));
  // A word may stand in for a longer name only when no other candidate shares it
  for (const c of out) {
    c.shortWords = [...new Set(c.keys.flatMap((k) => k.split(" ")))].filter(
      (w) =>
        w.length >= 3 &&
        !GENERIC_NAME_WORDS.has(w) &&
        !out.some((other) => other !== c && other.keys.some((k) => k.split(" ").includes(w))),
    );
  }
  return out;
}

/** How a name can be spelled: with its parenthetical gloss, without it, and by the gloss alone */
function nameKeys(name: string): string[] {
  const keys = [normKey(name), normKey(name.replace(/[(（][^)）]*[)）]/g, " "))];
  for (const match of name.matchAll(/[(（]([^)）]*)[)）]/g)) keys.push(normKey(match[1]));
  return [...new Set(keys.filter(Boolean))];
}

/** Where a candidate's name — or a word standing in for it — is written in a text: its first or last spot */
function nameHit(
  text: string,
  tokens: Token[],
  c: SpeakerCandidate,
  last = false,
): { at: number; to: number } | null {
  const found = c.keys
    .map((key) => ({ key, at: last ? phraseLast(tokens, key) : phraseAt(tokens, key) }))
    .filter((hit) => hit.at >= 0);
  if (found.length) {
    const best = found.reduce((a, b) => (last ? (b.at > a.at ? b : a) : b.at < a.at ? b : a));
    return { at: best.at, to: best.at + best.key.split(" ").length };
  }
  const short = tokens[last ? "findLastIndex" : "findIndex"](
    (t) => c.shortWords.includes(t.word) && capitalized(text, t),
  );
  return short >= 0 ? { at: short, to: short + 1 } : null;
}

/** Whether two names can be the same character: one is the other under a shorter form ("Mula" / "Mula Jutt") */
function samePerson(a: string, b: string): boolean {
  const words = (name: string) => normKey(name.replace(/[(（][^)）]*[)）]/g, " ")).split(" ").filter(Boolean);
  const [short, long] = [words(a), words(b)].sort((x, y) => x.length - y.length);
  return short.length > 0 && short.every((w) => long.includes(w));
}

// Share of a voice description a window repeats. Planners copy a character's
// voice nearly word for word next to its speaker id, so this is the surest
// link between an id and a character.
function voiceScore(voice: string | undefined, tokens: Token[]): number {
  if (!voice || voice.length < 12) return 0;
  if (phraseAt(tokens, voice) >= 0) return 4;
  const words = new Set(voice.split(" "));
  const present = new Set(tokens.map((t) => t.word));
  const recall = [...words].filter((w) => present.has(w)).length / words.size;
  return recall >= 0.85 ? 4 : recall >= 0.6 ? 3 : 0;
}

interface SpeakerMention {
  id: string;
  at: number;
  scores: Map<string, number>;
}

/**
 * Character name behind every `(S1)` id of the prompt, judged by what stands
 * next to each mention: the character's voice description, its name right
 * before the id, or its name elsewhere in the sentence. Scores are kept per
 * mention — planners do reuse one id for two characters — and a name that is
 * merely nearby counts for little, since it is often who is spoken to
 * ("… toward Hina … (S1) says:").
 */
function speakerMentions(
  prompt: string,
  blocks: BlockSpan[],
  candidates: SpeakerCandidate[],
): SpeakerMention[] {
  const mentions: SpeakerMention[] = [];
  if (!candidates.length) return mentions;
  for (const match of prompt.matchAll(SPEAKER_ID_RE)) {
    const at = match.index!;
    if (inside(blocks, at)) continue;
    const before = [...blocks].reverse().find((b) => b.end <= at);
    const next = blocks.find((b) => b.start > at);
    const from = Math.max(before ? before.end : 0, sentenceStart(prompt, at));
    const to = Math.min(next ? next.start : prompt.length, sentenceEnd(prompt, at));
    const beforeText = prompt.slice(from, at);
    const afterText = prompt.slice(at + match[0].length, to);
    const beforeTokens = tokenize(beforeText);
    const afterTokens = tokenize(afterText);
    const scores = new Map<string, number>();
    for (const c of candidates) {
      let score = voiceScore(c.voice, [...beforeTokens, ...afterTokens]);
      // "Hina (S1):" names the speaker outright — the name last written before
      // the id; a name earlier in the sentence is a lead, and one after the id
      // often who is spoken to
      const beforeHit = nameHit(beforeText, beforeTokens, c, true);
      if (beforeHit) score += beforeHit.to === beforeTokens.length ? 3 : 2;
      else if (nameHit(afterText, afterTokens, c)) score += 1;
      if (score > 0) scores.set(c.name, score);
    }
    mentions.push({ id: match[0], at, scores });
  }
  return mentions;
}

/**
 * The one name a mention points at, and how surely: its voice or a name
 * right next to the id settles it, a name that is merely nearby does not.
 */
const bestName = (scores: Map<string, number>): { name: string; sure: boolean } | null => {
  const ranked = [...scores.entries()].sort((a, b) => b[1] - a[1]);
  const [top] = ranked;
  if (!top || top[1] < 2) return null;
  // Another spelling of the same character is no rival
  const rival = ranked.find(([name], i) => i > 0 && !samePerson(name, top[0]));
  if (rival && rival[1] >= top[1]) return null;
  return { name: top[0], sure: top[1] >= 3 };
};

/**
 * Where the `(S1)` ids of a block sit in the prompt, earliest first. The cue
 * is the sentence before the block, which may tag a second character
 * ("Hina (S1), her face turned toward Mula (S2), says:"); a block may instead
 * be followed directly by its id (`<d>…</d> (S1) (voice: …)`), which then
 * must not be the next block's cue.
 */
function speakerIdAts(prompt: string, blocks: BlockSpan[], index: number): number[] {
  const { start, end } = blocks[index];
  const from = index > 0 ? blocks[index - 1].end : Math.max(0, start - CUE_LOOKBACK);
  const cueFrom = Math.max(from, sentenceStart(prompt, start));
  const ids = [...prompt.slice(cueFrom, start).matchAll(SPEAKER_ID_RE)];
  if (ids.length > 0) return ids.map((m) => cueFrom + m.index!);

  const after = prompt.slice(end, index < blocks.length - 1 ? blocks[index + 1].start : end + CUE_LOOKBACK);
  const trailing = /^(\s*\(S\d+\))/.exec(after);
  if (trailing && !/:\s*<d\b/i.test(after)) {
    return [end + trailing[1].length - trailing[1].trimStart().length];
  }
  return [];
}

/**
 * The mention whose id a block speaks with: the last of its cue, unless the
 * cue carries different ids — then the scripted line's speaker decides.
 */
function speakingMention(mentions: SpeakerMention[], scripted: string | null): SpeakerMention | null {
  const last = mentions[mentions.length - 1] ?? null;
  if (mentions.length < 2 || !scripted || new Set(mentions.map((m) => m.id)).size === 1) return last;
  const speaker = mentions.find((m) => samePerson(bestName(m.scores)?.name ?? "", scripted));
  return speaker ?? last;
}

/** Speaker of the scripted line a block carries verbatim, when it is unambiguous */
function scriptedSpeaker(text: string, scripted: DialogueLine[] | undefined): string | null {
  if (!scripted?.length) return null;
  const key = normKey(text);
  if (!key) return null;
  const lines = scripted
    .map((l) => ({ speaker: (l.speaker ?? "").trim(), key: normKey(l.line) }))
    .filter((l) => l.speaker && l.key);
  const only = (fits: (l: { key: string }) => boolean) => {
    const speakers = new Set(lines.filter(fits).map((l) => l.speaker));
    return speakers.size === 1 ? [...speakers][0] : null;
  };
  const exact = only((l) => l.key === key);
  if (exact) return exact;
  // A line split across sub-shots leaves only part of it in one block. Short
  // lines are not matched that way — almost anything contains them.
  return only((l) => key.length >= 12 && (l.key.includes(key) || key.includes(l.key)));
}

/**
 * The character a speech cue names as speaking. Only names before the cue's
 * first speech verb count: "… shouts up at Mula:" stages Mula as the listener.
 * Several names there, or none, leave the speaker unresolved.
 */
function cueSpeaker(
  cue: string,
  candidates: SpeakerCandidate[],
  subjects: Map<number, string>,
): string | null {
  const tokens = tokenize(cue);
  // Where each name is first written in the cue
  const firstHits = new Map<string, { name: string; at: number; to: number }>();
  const add = (name: string, hit: { at: number; to: number } | null) => {
    if (hit && (!firstHits.has(name) || hit.at < firstHits.get(name)!.at)) firstHits.set(name, { name, ...hit });
  };
  for (const c of candidates) add(c.name, nameHit(cue, tokens, c));
  // "<Subject 2> shouts:" points at that subject's definition
  for (const m of cue.matchAll(/<Subject\s+(\d+)>/gi)) {
    const name = subjects.get(Number(m[1]));
    if (name) {
      const at = tokens.filter((t) => t.at < m.index!).length;
      add(name, { at, to: at + 1 });
    }
  }
  // The longest of overlapping names wins ("Mula Jutt" over "Mula")
  const names = [...firstHits.values()]
    .sort((a, b) => b.to - b.at - (a.to - a.at))
    .filter((hit, i, all) => !all.slice(0, i).some((other) => other.at <= hit.at && hit.to <= other.to));
  if (!names.length) return null;
  const verbAt = tokens.findIndex((t) => SPEECH_VERBS.has(t.word));
  const speaking = names.filter((hit) => verbAt < 0 || hit.at < verbAt);
  return speaking.length === 1 ? speaking[0].name : null;
}

/**
 * A cue that hands its line to the narrator, whoever else it shows on screen:
 * "… lips remain completely closed as an off-screen narrator says". A plain
 * voice-over by a named character ("Ami speaks in an off-screen voiceover") is
 * not one — that name is trusted first.
 */
const narratorCue = (cue: string) => /\b(?:narrator|narration|storyteller)\b/i.test(cue);

export function parseShotDialogue(
  prompt: string,
  context: ShotDialogueContext = {},
): ShotDialogueLine[] {
  if (!prompt) return [];
  const blocks = dialogueBlocks(prompt);
  if (!blocks.length) return [];
  const subjects = subjectDefinitions(prompt);
  const candidates = speakerCandidates(prompt, subjects, context);
  const mentions = speakerMentions(prompt, blocks, candidates);
  // What the prompt as a whole says about an id — the fallback for a mention
  // whose own sentence names nobody
  const idNames = new Map<string, Map<string, number>>();
  for (const m of mentions) {
    const totals = idNames.get(m.id) ?? new Map<string, number>();
    for (const [name, score] of m.scores) totals.set(name, (totals.get(name) ?? 0) + score);
    idNames.set(m.id, totals);
  }
  const lines: ShotDialogueLine[] = [];
  blocks.forEach((block, index) => {
    const tag = LANGUAGE_TAG_RE.exec(block.inner);
    const languageTag = tag?.[1] ?? "";
    // One block is one line of the box, whatever whitespace it was written with
    const text = (tag ? block.inner.slice(tag[0].length) : block.inner).replace(/\s+/g, " ").trim();
    // A bare cue such as <d>[Silence]</d> is not speech
    if (!text) return;
    const scriptSpeaker = scriptedSpeaker(text, context.scripted);
    const cues = speakerIdAts(prompt, blocks, index);
    const mention = speakingMention(
      cues.map((at) => mentions.find((m) => m.at === at)).filter((m): m is SpeakerMention => !!m),
      scriptSpeaker,
    );
    const speakerId = mention?.id ?? null;
    const cue = prompt.slice(
      Math.max(index > 0 ? blocks[index - 1].end : 0, sentenceStart(prompt, block.start)),
      block.start,
    );
    const own = mention ? bestName(mention.scores) : null;
    const speaker =
      // What this block's own mention says, once its voice or a name right next to the id settles it
      (own?.sure ? own.name : null) ??
      scriptSpeaker ??
      own?.name ??
      // A mention naming nobody falls back to the prompt's other uses of its id
      (mention && bestName(idNames.get(mention.id)!))?.name ??
      (narratorCue(cue) ? "Narrator" : null) ??
      cueSpeaker(cue, candidates, subjects) ??
      (/\bvoice-?over\b/i.test(cue) ? "Voice-over" : null) ??
      // A shot that lists one character has nobody else to speak
      (context.shotCharacters?.length === 1 ? context.shotCharacters[0] : null) ??
      speakerId ??
      "Unknown";
    lines.push({ index, start: block.start, end: block.end, speaker, speakerId, languageTag, text });
  });
  return lines;
}

/** The dialogue box's text: one `Speaker : line` per block */
export const formatDialogueLines = (lines: ShotDialogueLine[]): string =>
  lines.map((l) => `${l.speaker} : ${l.text}`).join("\n");

/** `Speaker : words` — the first colon separates them; a line without one is words only */
function parseEditedLine(line: string): EditedLine {
  const match = /^(.*?)\s*:\s*(.*)$/.exec(line);
  return match
    ? { label: match[1].trim(), text: match[2].trim() }
    : { label: "", text: line.trim() };
}

/** Closeness of two normalized texts: twice the characters they share ÷ their total length */
function similarity(a: string, b: string): number {
  if (!a || !b) return 0;
  let prev = new Array<number>(b.length + 1).fill(0);
  for (let i = 0; i < a.length; i++) {
    const cur = new Array<number>(b.length + 1).fill(0);
    for (let j = 1; j <= b.length; j++) {
      cur[j] = a[i] === b[j - 1] ? prev[j - 1] + 1 : Math.max(prev[j], cur[j - 1]);
    }
    prev = cur;
  }
  return (2 * prev[b.length]) / (a.length + b.length);
}

// Pairing a line with a block is worth a little on its own, so an equal
// number of lines and blocks pairs up in order even when every word changed
const PAIR_BONUS = 0.05;
// An unchanged speaker label is a hint, never proof, that a line is the same one
const SAME_SPEAKER_BONUS = 0.15;

/**
 * Order-preserving match of the box's edited lines onto the blocks they came
 * from: for each edited line the index of its block, or null when the line is
 * new. Lines equal to a block's words are anchors; between two anchors the
 * most alike lines and blocks pair up, and what remains is new or removed.
 */
function alignEdited(edited: EditedLine[], lines: ShotDialogueLine[]): (number | null)[] {
  const m = edited.length;
  const n = lines.length;
  const score = (i: number, j: number) => {
    const a = normKey(edited[i].text);
    const b = normKey(lines[j].text);
    const text = a && a === b ? 1 : similarity(a, b);
    return text + (edited[i].label && edited[i].label === lines[j].speaker ? SAME_SPEAKER_BONUS : 0);
  };
  type Choice = "pair" | "new" | "removed";
  const best: number[][] = [[...new Array<number>(n + 1).fill(0)]];
  const choice: Choice[][] = [[...new Array<Choice>(n + 1).fill("removed")]];
  for (let i = 1; i <= m; i++) {
    best.push([0]);
    const row: Choice[] = ["new"];
    for (let j = 1; j <= n; j++) {
      const pair = best[i - 1][j - 1] + score(i - 1, j - 1) + PAIR_BONUS;
      const newLine = best[i - 1][j];
      const removed = best[i][j - 1];
      // Ties keep the order: a line goes to the earliest block it fits
      if (pair > removed && pair >= newLine) {
        best[i][j] = pair;
        row[j] = "pair";
      } else if (newLine > removed) {
        best[i][j] = newLine;
        row[j] = "new";
      } else {
        best[i][j] = removed;
        row[j] = "removed";
      }
    }
    choice.push(row);
  }
  const pairs: (number | null)[] = new Array<number | null>(m).fill(null);
  let i = m;
  let j = n;
  while (i > 0 && j > 0) {
    if (choice[i][j] === "pair") {
      pairs[i - 1] = j - 1;
      i--;
      j--;
    } else if (choice[i][j] === "new") {
      i--;
    } else {
      j--;
    }
  }
  return pairs;
}

/** Spoken words as they go back into a block: no tags of their own, one line */
const cleanSpeech = (text: string) => text.replace(/<\/?d>/gi, "").replace(/\s+/g, " ").trim();

/** Close the gap a removed block left behind, keeping the sentence readable */
function joinAt(text: string, at: number): string {
  const before = text.slice(0, at).replace(/\s+$/, "");
  let after = text.slice(at);
  const first = after[0] ?? "";
  // "… in profile: <d>…</d>. In the middle" — the cue's colon already closed
  // the sentence, so a lone full stop right after the block is a leftover
  if (/[.!?।۔؟]/.test(first) && /[:;,،]$/.test(before)) {
    after = after.replace(/^[.!?।۔؟](?![.!?।۔؟])/, "");
  }
  if (!after) return before;
  // Anything that is not whitespace or a closing/sentence mark keeps the
  // separator the block stood on ("… gritted: <d>…</d> The camera keeps")
  if (!/[\s.,;:!?)،۔।—"”’\]]/.test(after[0])) return `${before} ${after}`;
  return `${before}${after}`;
}

/**
 * Write the dialogue box's edited text back into the prompt. Lines pair up
 * with the blocks they were shown from (see `alignEdited`): a changed line
 * rewrites its block's words — the `[Urdu]` tag and everything outside the
 * block stay as they were — an emptied or deleted line removes its block, and
 * a new line is reported in `added` since there is no place to put it.
 */
export function applyDialogueEdits(
  prompt: string,
  lines: ShotDialogueLine[],
  editedText: string,
): DialogueEditResult {
  const edited = editedText
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
    .map(parseEditedLine);
  const pairs = alignEdited(edited, lines);
  const edits: { start: number; end: number; inner?: string }[] = [];
  const kept = new Set<number>();
  let updated = 0;
  let removed = 0;
  let added = 0;

  edited.forEach((line, i) => {
    const j = pairs[i];
    if (j === null) {
      if (line.text) added++;
      return;
    }
    kept.add(j);
    const original = lines[j];
    const text = cleanSpeech(line.text);
    if (!text) {
      edits.push({ start: original.start, end: original.end });
      removed++;
    } else if (text !== original.text) {
      const tagged = !LANGUAGE_TAG_ONLY_RE.test(text) && original.languageTag;
      edits.push({
        start: original.start,
        end: original.end,
        inner: tagged ? `${original.languageTag} ${text}` : text,
      });
      updated++;
    }
  });
  lines.forEach((line, j) => {
    if (!kept.has(j)) {
      edits.push({ start: line.start, end: line.end });
      removed++;
    }
  });

  // Last block first, so the offsets of the others stay valid
  let out = prompt;
  for (const edit of edits.sort((a, b) => b.start - a.start)) {
    if (edit.inner !== undefined) {
      out = `${out.slice(0, edit.start)}<d>${edit.inner}</d>${out.slice(edit.end)}`;
      continue;
    }
    // The block's own plain-space separator goes with it when another one
    // precedes it; a newline after the block is kept
    const to =
      /[ \t]/.test(out[edit.start - 1] ?? "") && /[ \t]/.test(out[edit.end] ?? "") ? edit.end + 1 : edit.end;
    out = out.slice(0, edit.start) + out.slice(to);
    out = joinAt(out, edit.start);
  }
  return { prompt: out, updated, removed, added };
}

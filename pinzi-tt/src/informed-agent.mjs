// Rule-aware baseline for Piece by Piece. Sees only {observation, legal}.
// K1: the meaning part names the field of the meaning (a literate reader's table below).
// K2: the sound part sounds like the character: prefer the same final (rhyme), then the same initial.
// K3: when no part sounds close, the character is a meaning compound (会意): use the known compounds.
// It does not know which pairs are real characters, so it can still build a fake one (e.g. 扛 káng
// rhymes with 方 fāng, not with 工 gōng) and then tries the next candidate.
const FIELD = {
  'clear, as in clear tea': 'water', 'to steep, as in steeping tea': 'water', 'warm feeling': 'heart',
  'to invite guests': 'speech', 'sunny, as in a sunny day': 'sun', eyeball: 'eye', 'polished, as in polished rice': 'rice',
  'to hug': 'hand', 'to run a race': 'foot', firecracker: 'fire', 'full after a meal': 'food', 'long robe': 'cloth',
  mum: 'woman', 'to spin thread': 'silk', fragrant: 'grass', 'red, as in red cloth': 'silk', 'flower bud': 'grass',
  'to shoulder a load': 'hand', 'canteen meals': 'person',
};
const COMPOUND = {
  'to rest': ['person', 'tree'], bright: ['sun', 'moon'], woods: ['tree', 'tree'], 'blazing hot': ['fire', 'fire'],
  'pointed, as in a pointed knife': ['small', 'big'], 'man, as in menswear': ['field', 'power'],
};
const INITIALS = ['zh', 'ch', 'sh', 'b', 'p', 'm', 'f', 'd', 't', 'n', 'l', 'g', 'k', 'h', 'j', 'q', 'x', 'r', 'z', 'c', 's', 'y', 'w'];
const plain = (s) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').replace('ü', 'v');
function split(py) {
  const p = plain(py);
  const ini = INITIALS.find((i) => p.startsWith(i)) || '';
  return { ini, fin: p.slice(ini.length), tone: py };
}
function similarity(a, b) {
  const x = split(a), y = split(b);
  return (x.fin === y.fin ? 2 : 0) + (x.ini === y.ini ? 1 : 0) + (a === b ? 0.5 : 0);
}

let failed = new Set();
let customer = -1;
export function reset() { failed = new Set(); customer = -1; }
export function act({ observation: o, legal }) {
  const ids = new Set(legal.map((a) => (typeof a === 'string' ? a : a.id)));
  if (o.customer !== customer) { customer = o.customer; failed = new Set(); }
  if (o.last === 'fake' || o.last === 'wrong') failed.add(lastPair);
  const compound = COMPOUND[o.wantMeaning];
  // Ranked candidate pairs, best first.
  const pairs = [];
  if (compound) pairs.push(compound);
  const field = FIELD[o.wantMeaning];
  const aList = field ? [field, ...o.rackA.map((p) => p.id).filter((id) => id !== field)] : o.rackA.map((p) => p.id);
  const bList = [...o.rackB].sort((p, q) => similarity(q.sound, o.wantSound) - similarity(p.sound, o.wantSound)).map((p) => p.id);
  for (const a of aList) for (const b of bList) pairs.push([a, b]);
  const choice = pairs.find(([a, b]) => !failed.has(`${a}+${b}`) && (o.slotA ? o.slotA === a : ids.has(`a-${a}`)) && (o.slotB ? o.slotB === b : ids.has(`b-${b}`)));
  if (!choice) return ids.has('clear') ? 'clear' : 'wait';
  lastPair = `${choice[0]}+${choice[1]}`;
  if (!o.slotA) return `a-${choice[0]}`;
  if (!o.slotB) return `b-${choice[1]}`;
  return 'wait';
}
let lastPair = '';

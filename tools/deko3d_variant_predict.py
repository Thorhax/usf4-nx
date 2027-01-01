"""ssasr-nx (2026-12-02; the user: "the ultimate goal is to have tools that can generate all the variants a game needs
based on a small subset of the game i.e. running the game for 10 mins", and "I want the predictor to compile the shaders
offline because the switch's cpu is doo doo"): the pipelines a whole game asks for, predicted from a short play's
pipeline list, written for tools/deko3d_variant_cache.py --predicted (which compiles them on the PC, or the installer's
variants.txt in the player's browser): the console compiles none of them.

What a list records (docs/ssasr-notes.md "The variant predictor"): most of a course's new stage variants (about 92 % in
the 1.0.1 regen races) are on pixel shaders no earlier race drew, not new constants on known ones. And a pixel stage's
constants are a function of two things:
  - the shader's own texture fetch mask (its shader table entry), which decides which fetch slots have words at all
    (render/draw.cpp SasrtSpecWordsOf / SasrtPlainFetchMask): 926 bit r, 934-936 bit r, the conversion words 950 + r /
    958 + r / 966 + r (r < 8) and 1300 + r / 1316 + r / 1332 + r (8 <= r < 16), the scale-code nibbles of 1350-1355, the
    texel-step bits of 1401 / 1402;
  - the draw: its render state (alpha function 903, depth writes, the output trim 901, the flags) and the texture bound
    in each slot (its words).
So a known draw's record can be moved onto another shader: its slots' words taken out where the new shader samples
nothing, filled in from the slot's most common words where it samples a slot the template did not, and the rest (the
draw's state, the vertex shader's words) kept. Which draws a shader never seen will have is guessed from its nearest
seen shaders (the float constant registers they read, the fetch mask): materials of one kind read the same registers.

Every record of the list also comes with its bare twin (the key before the draw's spec words: the flags, 901 and 929
only; every full record of the regen list has one), so each predicted record brings its twin too.

    python tools/deko3d_variant_predict.py --sample LIST [--sample LIST ...] --table shader_cache_deko3d.cpp
        --glsl out/deko3d_shaders/glsl_opt --out predicted.txt [--min-score S] [--vs-pairings 8] [--neighbours 10]
    python tools/deko3d_variant_cache.py --list LIST --predicted predicted.txt ...   (compiled on the PC)"""
import argparse
import collections
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deko3d_variant_cache as dvc  # noqa: E402

ZERO = '0' * 16
# The draw's state, the part of a record a shader's fetch mask does not decide (bare twins keep BARE).
STATE = (-1, -2, -3, 901, 903, 909, 910, 924, 925, 927, 929, 975, 976, 977, 990, 1360, 1378, 1403, 1404, 1405, 1406,
         1407, 1408, 1409)
BARE = (-1, -2, -3, 901, 929)
SLOT_BITS = (926, 934, 935, 936)  # bit r of each: slot r (bit 31 of 926 and of 934-936 is the draw's)


def read_table(path):
    """{shader hash: (texture fetch mask, the float constant registers it reads)} from a shader table source
    (shader_cache_*.cpp: { hash, 4 offsets, specConstantsMask, vertexFetchMemoryMask, textureFetchMask,
    { memExportConstants[8] }, { floatConstants[8] }, ... })."""
    pat = re.compile(r'\{ 0x([0-9A-Fa-f]+), (?:[0-9]+, ){4}(?:0x[0-9A-Fa-f]+|[0-9]+), (?:0x[0-9A-Fa-f]+|[0-9]+), '
                     r'(0x[0-9A-Fa-f]+|[0-9]+), \{[^}]*\},?\s*\{([^}]*)\}')
    out = {}
    for m in pat.finditer(open(path, encoding='utf-8').read()):
        words = [int(x, 0) for x in m.group(3).split(',')]
        regs = frozenset(i * 32 + b for i, w in enumerate(words) for b in range(32) if w >> b & 1)
        out['%016X' % int(m.group(1), 16)] = (int(m.group(2), 0), regs)
    return out


def conv_ids(r):
    """The conversion / 3D exponent / cube exponent word constants of fetch slot r (none past 15)."""
    if r < 8:
        return (950 + r, 958 + r, 966 + r)
    if r < 16:
        return (1300 + r, 1316 + r, 1332 + r)
    return ()


def slot_fields(spec, r):
    """Fetch slot r's part of a record, slot-independent: its bits of 926 / 934-936 / 1401 / 1402, its three words,
    its three scale nibbles (2D, 3D, cube)."""
    bits = tuple((spec.get(c, 0) >> r) & 1 for c in SLOT_BITS)
    if r >= 16:
        return bits + (0, 0) + (None,) * 6
    bits += ((spec.get(1401, 0) >> r) & 1, (spec.get(1402, 0) >> r) & 1)
    words = tuple(spec.get(c) for c in conv_ids(r))
    nibs = tuple((spec.get(1350 + 2 * d + r // 8, 0) >> (4 * (r % 8))) & 15 for d in range(3))
    return bits + words + nibs


def put_slot(spec, r, fields):
    """Fetch slot r's part set to fields (slot_fields' form; None words left out); constants that end 0 are dropped, as
    read_list leaves them out."""
    for c, b in zip(SLOT_BITS, fields[:4]):
        spec[c] = (spec.get(c, 0) & ~(1 << r)) | (b << r)
    if r < 16:
        for c, b in zip((1401, 1402), fields[4:6]):
            spec[c] = (spec.get(c, 0) & ~(1 << r)) | (b << r)
        for c, w in zip(conv_ids(r), fields[6:9]):
            if w is None:
                spec.pop(c, None)
            else:
                spec[c] = w
        for d, nib in enumerate(fields[9:12]):
            k, sh = 1350 + 2 * d + r // 8, 4 * (r % 8)
            spec[k] = (spec.get(k, 0) & ~(15 << sh)) | ((nib or 0) << sh)
    for c in SLOT_BITS + (1401, 1402) + tuple(range(1350, 1356)):
        if c in spec and not spec[c]:
            del spec[c]


EMPTY_SLOT = (0, 0, 0, 0, 0, 0, None, None, None, 0, 0, 0)


def is_full(spec):
    """A record with its draw's spec words (not a bare key)."""
    return any(k == 926 or k >= 930 for k in spec if k >= 0 and k not in (929,))


def context(spec):
    """The draw's context: 1x (bit 31 of 926: 1x targets, every sampled texture at scale code 0; the menus) or scaled
    (the races' internal resolution). A slot's scale codes follow it, so profiles and states are kept per context."""
    return spec.get(926, 0) >> 31


def state_key(spec):
    return tuple((k, spec.get(k)) for k in STATE) + (('1x', context(spec)),)


def transplant(spec, mask_from, mask_to, profiles):
    """A record of a shader with fetch mask mask_from moved onto one with mask_to."""
    out = dict(spec)
    ctx = context(spec)
    for r in range(31):
        if mask_from >> r & 1 and not mask_to >> r & 1:
            put_slot(out, r, EMPTY_SLOT)
        elif mask_to >> r & 1 and not mask_from >> r & 1:
            put_slot(out, r, profiles(r, ctx))
    return out


class Predictor:
    def __init__(self, table, glsl_dir, neighbours=10, states=3, vs_groups=24):
        self.table, self.glsl_dir, self.k, self.states = table, glsl_dir, neighbours, states
        self._glsl = {}
        self.vs_groups = vs_groups
        self.global_count = 8  # the sample's most common draw states every pixel shader also gets (low scores)

    def candidates(self):
        """Every pixel shader the port has GLSL and a table entry for."""
        out = []
        for name in sorted(os.listdir(self.glsl_dir)):
            m = re.fullmatch(r'ps_([0-9A-Fa-f]{16})\.glsl', name)
            if m and m.group(1).upper() in self.table:
                out.append(m.group(1).upper())
        return out

    def fit(self, pipelines):
        """pipelines: read_list(..., primary_only=True)'s (hashes, spec) of the sample."""
        self.seen = collections.defaultdict(list)  # ps -> its full records [(vs, spec)]
        self.slot = collections.defaultdict(collections.Counter)
        self.any_slot = collections.defaultdict(collections.Counter)
        self.sample = set()
        for (vs, ps), spec in pipelines:
            self.sample.add((vs, ps, tuple(sorted(spec.items()))))
            if ps == ZERO or ps not in self.table or not is_full(spec):
                continue
            self.seen[ps].append((vs, spec))
            mask, ctx = self.table[ps][0], context(spec)
            for r in range(31):
                if mask >> r & 1:
                    f = slot_fields(spec, r)
                    self.slot[r, ctx][f] += 1
                    self.any_slot[ctx][f] += 1
        self.seen_list = sorted(self.seen)
        self.with_state = collections.defaultdict(set)
        for q, recs in self.seen.items():
            for _, spec in recs:
                self.with_state[state_key(spec)].add(q)
        n = max(1, len(self.seen))
        self.global_states = [(key, len(qs) / n) for key, qs in
                              sorted(self.with_state.items(), key=lambda x: -len(x[1]))[:self.global_count]]
        self.sample_vs = {vs for (vs, ps), _ in pipelines}
        use = collections.Counter(vs for (vs, ps), _ in pipelines if vs != ZERO)
        self.vs_by_use = [vs for vs, _ in use.most_common()]
        self.all_vs = sorted(m.group(1).upper() for m in (re.fullmatch(r'vs_([0-9A-Fa-f]{16})\.glsl', n)
                                                          for n in os.listdir(self.glsl_dir)) if m)

    def profile(self, r, ctx):
        c = self.slot.get((r, ctx)) or self.slot.get((r, 1 - ctx)) or self.any_slot.get(ctx)
        return c.most_common(1)[0][0] if c else EMPTY_SLOT

    def similarity(self, a, b):
        (ma, ra), (mb, rb) = self.table[a], self.table[b]
        regs = len(ra & rb) / max(1, len(ra | rb))
        bits = bin(ma & mb).count('1') / max(1, bin(ma | mb).count('1'))
        return regs + 0.5 * (ma == mb) + 0.25 * bits

    def predict_shader(self, ps):
        """The predicted full records of pixel shader ps, each with a score (0-1, how sure): the draw states its
        nearest seen shaders have (score: the state's share of their similarity-weighted votes; a state's 1x and scaled
        contexts apart), each from the nearest neighbour that has it, moved onto ps's fetch mask; then the sample's
        most common states the neighbours do not have (a quarter of their share of the sample's shaders)."""
        near = sorted(((self.similarity(ps, q), q) for q in self.seen_list if q != ps), reverse=True)[:self.k]
        score = collections.Counter()
        best = {}
        for sim, q in near:
            for vs, spec in self.seen[q]:
                key = state_key(spec)
                if key not in best:
                    best[key] = (q, vs, spec)
            for key in {state_key(spec) for _, spec in self.seen[q]}:
                score[key] += sim
        total = sum(score.values()) or 1.0
        scored = {key: s / total for key, s in score.items()}
        for key, share in self.global_states:
            if key not in scored:
                q = max(self.with_state[key], key=lambda x: self.similarity(ps, x))
                best[key] = (q,) + next((vs, spec) for vs, spec in self.seen[q] if state_key(spec) == key)
                scored[key] = 0.25 * share
        out = []
        for key, sc in sorted(scored.items(), key=lambda x: -x[1]):
            q, vs, spec = best[key]
            out.append((self.vertex_shader(ps, key, near, vs),
                        transplant(spec, self.table[q][0], self.table[ps][0], self.profile), sc))
        return out

    def glsl(self, prefix, h):
        k = (prefix, h)
        if k not in self._glsl:
            p = os.path.join(self.glsl_dir, f'{prefix}_{h}.glsl')
            self._glsl[k] = open(p, 'rb').read().decode('utf-8') if os.path.isfile(p) else None
        return self._glsl[k]

    def fits(self, vs, ps):
        """A vertex shader writes every input the pixel shader reads and none of them as a constant zero (constant
        906, which no recorded pairing has: the game pairs a pixel shader with vertex shaders made for it)."""
        if vs == ZERO:
            return False
        v, p = self.glsl('vs', vs), self.glsl('ps', ps)
        if v is None or p is None:
            return False
        ins = dvc.location_mask(p, dvc.LOC_IN_RE)
        return ins & ~dvc.location_mask(v, dvc.LOC_OUT_RE) == 0 and not dvc.vs_zero_mask(v) & ins

    def vertex_shader(self, ps, key, near, default):
        """The template's vertex shader if it fits ps, else the first that fits among the vertex shaders the nearest
        shaders were drawn with (that draw state first), else the template's."""
        order = [default] + [vs for _, q in near for vs, s in self.seen[q] if state_key(s) == key]
        order += [vs for _, q in near for vs, _ in self.seen[q]]
        order += self.vs_by_use + self.all_vs  # (any that fits gives the pixel stage the same constants)
        for vs in dict.fromkeys(order):
            if self.fits(vs, ps):
                return vs
        return default

    # The vertex stage's part of a record (render/draw.cpp SasrtSpecWordsOf's vertex words, the fetch types): taken from
    # the nearest seen vertex shader when a vertex shader no record has is predicted.
    VS_KEYS = (-1, -2, 904, 920, 921, 922, 923, 932, 940, 941, 942, 943, 944, 945, 1377) + tuple(range(1361, 1377)) + \
        tuple(range(1384, 1396))

    def declared(self, prefix, h):
        text = self.glsl(prefix, h)
        return frozenset(c for c, _ in dvc.spec_defaults(text)) if text else frozenset()

    def vs_similarity(self, a, b):
        ra = self.table[a][1] if a in self.table else frozenset()
        rb = self.table[b][1] if b in self.table else frozenset()
        return len(ra & rb) / max(1, len(ra | rb)) + (self.declared('vs', a) == self.declared('vs', b))

    def predict_vertex_shaders(self, records, groups=2):
        """Records for every vertex shader: each paired with known pixel records (the sample's and the predicted ones)
        whose pixel shader it can feed (constant 905 is what the pairing decides: the outputs that pixel shader reads),
        the most common pairings first; its vertex words its own where a record has them, else the nearest seen vertex
        shader's."""
        seen_vs = {}
        for (vs, ps), spec in records:
            if vs != ZERO and is_full(spec):
                seen_vs.setdefault(vs, spec)
        ins = {}
        for (vs, ps), spec in records:
            if ps != ZERO and ps not in ins and is_full(spec) and self.glsl('ps', ps):
                ins[ps] = (dvc.location_mask(self.glsl('ps', ps), dvc.LOC_IN_RE), spec)
        out = []
        for v in self.all_vs:
            if v not in seen_vs and v in self.sample_vs:
                continue  # (drawn only without a pixel shader's words: its records are the sample's)
            text = self.glsl('vs', v)
            outs, zero = dvc.location_mask(text, dvc.LOC_OUT_RE), dvc.vs_zero_mask(text)
            group = collections.defaultdict(list)
            for ps, (m, spec) in ins.items():
                if m & ~outs == 0 and not m & zero:
                    group[m & outs].append((ps, spec))
            if not group or not seen_vs:
                continue
            # its own words where a record has it, else the nearest seen vertex shader's
            u = v if v in seen_vs else max(seen_vs, key=lambda x: self.vs_similarity(v, x))
            words = {k: seen_vs[u][k] for k in self.VS_KEYS if k in seen_vs[u]}
            members_total = sum(len(g) for g in group.values())
            for m, members in sorted(group.items(), key=lambda g: -len(g[1]))[:groups]:
                ps, spec = members[0]
                s = {k: x for k, x in spec.items() if k not in self.VS_KEYS}
                s.update(words)
                out.append(((v, ps), s, len(members) / members_total))
        return out

    def predict(self, extra_for_seen=True, min_score=0.0):
        """[(hashes, spec, score)], best first: for every candidate pixel shader the sample did not draw (and, with
        extra_for_seen, every one it drew) its predicted records and their bare twins; then every vertex shader's
        pairings. A record made more than once keeps its best score; those under min_score are left out."""
        best = {}

        def add(vs, ps, spec, sc):
            for s in (spec, {k: v for k, v in spec.items() if k in BARE}):
                key = (vs, ps, tuple(sorted(s.items())))
                if key not in self.sample and sc > best.get(key, -1.0):
                    best[key] = sc
        for ps in self.candidates():
            if ps in self.seen and not extra_for_seen:
                continue
            for vs, spec, sc in self.predict_shader(ps):
                add(vs, ps, spec, sc)
        known = [((vs, ps), dict(items)) for vs, ps, items in self.sample]
        known += [((vs, ps), dict(items)) for (vs, ps, items), sc in best.items() if sc >= max(min_score, 0.1)]
        for (vs, ps), spec, sc in self.predict_vertex_shaders(known, self.vs_groups):
            add(vs, ps, spec, sc)
        return [((vs, ps), dict(items), sc) for (vs, ps, items), sc in sorted(best.items(), key=lambda x: -x[1])
                if sc >= min_score]

    def predict_pairs(self, predicted, pairs, per_shader=6, score=0.9):
        """Port 2013 (splatterhouse-nx, 2026-12-26; --pairs): pairings known from elsewhere, such as the pipelines of a Xenia shader cache:
        each recorded pixel shader's best records (the sample's first) with each vertex shader it was drawn with, that one's words from the
        best record that has it. They get 'score' or more, whether the predictor had them or not. A pairing with a shader no record has is
        counted and left out; nothing the sample holds comes back."""
        own, words = collections.defaultdict(list), {}
        for vs, ps, items in self.sample:
            if ps != ZERO and is_full(dict(items)):
                own[ps].append((2.0, vs, items))
        for (vs, ps), spec, sc in predicted:
            if ps != ZERO and is_full(spec):
                own[ps].append((sc, vs, tuple(sorted(spec.items()))))
        for rows in own.values():
            rows.sort(key=lambda r: (-r[0], r[1], r[2]))  # (the sample is a set: one order in every run)
        for ps in sorted(own):
            for sc, vs, items in own[ps]:
                if sc > words.get(vs, (-1.0,))[0]:
                    words[vs] = sc, {k: x for k, x in items if k in self.VS_KEYS}
        best = {(vs, ps, tuple(sorted(s.items()))): sc for (vs, ps), s, sc in predicted}
        made = missing = 0
        for vs, ps in sorted(set(pairs)):
            if ps == ZERO:
                continue
            if ps not in own or vs not in words:
                missing += 1
                continue
            made += 1
            states = set()
            for sc, _, items in own[ps]:
                state = tuple(kv for kv in items if kv[0] not in self.VS_KEYS)
                if state in states:
                    continue
                states.add(state)
                spec = {**dict(state), **words[vs][1]}
                for s in (spec, {k: v for k, v in spec.items() if k in BARE}):
                    key = (vs, ps, tuple(sorted(s.items())))
                    if key not in self.sample:
                        best[key] = max(best.get(key, 0.0), score)
                if len(states) >= per_shader:
                    break
        print(f'deko3d_variant_predict: {made} known pairings given records, {missing} without any to give')
        return [((vs, ps), dict(items), sc) for (vs, ps, items), sc in sorted(best.items(), key=lambda x: (-x[1], x[0]))]

    @staticmethod
    def read_pairs(path):
        """a pairing a line, 'VS PS' (16 hex digits each, as the shaders' files are named); '#' begins a comment"""
        out = set()
        for n, l in enumerate(open(path, encoding='utf-8'), 1):
            w = l.split('#')[0].split()
            if not w:
                continue
            if len(w) < 2 or not all(len(x) == 16 and set(x) <= set('0123456789abcdefABCDEF') for x in w[:2]):
                sys.exit(f'deko3d_variant_predict: {path}, line {n}: not a pairing (VS PS)')
            out.add((w[0].upper(), w[1].upper()))
        return out

    # mua-nx (2026-12-06): the boolean constants. A pixel stage's record also carries the game's boolean shader constants
    # it declares (spec constants 1000 + b; MUA: 1128-1149), set per draw by the game, not by the shader's fetch mask
    # or the draw state the predictor moves between shaders. In MUA's stock run every record the cache lacked (21 of 327)
    # equalled a known record but for these words. Two ways to fill them in, both offline:
    #   - swaps: every known record (the sample's and the predicted) with each of the --bool-swaps most common whole
    #     boolean vectors the sample has (projected onto the shader's own booleans);
    #   - the independent group (--bool-independent, e.g. MUA's per-light enables 1132-1140): for the sample's own
    #     records, every combination of the group's bits the shader declares, with each observed pattern of its other
    #     booleans. Combinations no run drew (the light 1-0-1-0-0-0 that missed) come from here.
    BOOL_RANGE = range(1000, 1300)

    def bool_ids(self, ps):
        text = self.glsl('ps', ps)
        return frozenset(c for c, _ in dvc.spec_defaults(text) if c in self.BOOL_RANGE) if text else frozenset()

    def predict_bools(self, pipelines, predicted, swaps=8, independent=()):
        vecs = collections.Counter()
        for (vs, ps), spec in pipelines:
            v = tuple(sorted((c, x) for c, x in spec.items() if c in self.BOOL_RANGE))
            if v:
                vecs[v] += 1
        sample_full = [((vs, ps), spec) for (vs, ps), spec in pipelines if ps != ZERO and is_full(spec)]
        known = {(vs, ps, tuple(sorted(s.items()))) for (vs, ps), s in sample_full}
        known |= {(vs, ps, tuple(sorted(s.items()))) for (vs, ps), s, _ in predicted}
        known |= self.sample
        out = {}

        def add(vs, ps, base, words):
            s = dict(base)
            s.update(words)
            key = (vs, ps, tuple(sorted(s.items())))
            if key not in known and key not in out:
                out[key] = 0.01

        def projected(ids, skip=()):
            c = collections.Counter()
            need = [i for i in ids if i not in skip]
            for v, n in vecs.items():
                pv = tuple((i, x) for i, x in v if i in ids and i not in skip)
                if len(pv) == len(need):
                    c[pv] += n
            return c

        cache = {}
        for (vs, ps), spec, _ in [(h, s, 1.0) for h, s in sample_full] + list(predicted):
            if ps == ZERO or not is_full(spec):
                continue
            ids = self.bool_ids(ps)
            if not ids:
                continue
            base = {k: v for k, v in spec.items() if k not in self.BOOL_RANGE}
            if ('w', ids) not in cache:
                cache['w', ids] = [pv for pv, _ in projected(ids).most_common(swaps)]
            for pv in cache['w', ids]:
                add(vs, ps, base, pv)
        group = tuple(independent)
        for (vs, ps), spec in sample_full:
            ids = self.bool_ids(ps)
            bits = [i for i in group if i in ids]
            if not bits:
                continue
            base = {k: v for k, v in spec.items() if k not in self.BOOL_RANGE}
            if ('o', ids) not in cache:
                cache['o', ids] = list(projected(ids, set(group))) or [()]
            for other in cache['o', ids]:
                for n in range(1 << len(bits)):
                    add(vs, ps, base, other + tuple((b, n >> j & 1) for j, b in enumerate(bits)))
        return [((vs, ps), dict(items), sc) for (vs, ps, items), sc in out.items()]

    # Port 1983 (28 December 2026; spacemarine-nx's tools/sm_enrich_predicted_v9.py adds one such word, 1403, by hand): one word at a time.
    # In Beautiful Katamari's recordings nearly every variant that a sample and the predictions above lacked was a drawn shader with one
    # word of its draw changed: the alpha function (903), or whether the draw's textures are of another size than the screen's (bit 31 of 926).
    # So each record of the sample is also given, one at a time:
    #   - every value the sample has of a word of the draw's state (STATE) or of the vertex stage's (VERTEX_WORDS) that some shader drew with two values,
    #     all else the same;
    #   - every value the sample has of the alpha function, and the other size of target.
    # Few and near: a tenth of the predictions' number. The score is the share of the sample's records that have the value (at most 0.99).
    VERTEX_WORDS = (932, 1403)
    ALWAYS = (903,)

    def predict_twins(self, pipelines, predicted):
        full = [((vs, ps), spec) for (vs, ps), spec in pipelines if ps != ZERO and is_full(spec)]
        words = [w for w in dict.fromkeys(STATE + self.VERTEX_WORDS) if w >= 0 and w != 926]
        values = {w: collections.Counter(spec.get(w) for _, spec in full) for w in words}
        groups = {w: collections.defaultdict(set) for w in words}
        for (vs, ps), spec in full:
            whole = tuple(sorted(spec.items()))
            for w in words:
                if len(values[w]) > 1:
                    groups[w][vs, ps, tuple(i for i in whole if i[0] != w)].add(spec.get(w))
        moving = [w for w in words if len(values[w]) > 1 and (w in self.ALWAYS or any(len(v) > 1 for v in groups[w].values()))]
        known = {(vs, ps, tuple(sorted(s.items()))) for (vs, ps), s in full}
        known |= {(vs, ps, tuple(sorted(s.items()))) for (vs, ps), s, _ in predicted}
        out = {}

        def add(vs, ps, spec, score):
            key = (vs, ps, tuple(sorted(spec.items())))
            if key not in known:
                out[key] = max(out.get(key, 0.0), min(score, 0.99))

        for (vs, ps), spec in full:
            for w in moving:
                for value, n in values[w].items():
                    if value != spec.get(w):
                        s = {k: v for k, v in spec.items() if k != w}
                        if value is not None:
                            s[w] = value
                        add(vs, ps, s, n / len(full))
            s = dict(spec)
            s[926] = spec.get(926, 0) ^ (1 << 31)
            if not s[926]:
                del s[926]  # (as read_list leaves out what ends as 0)
            add(vs, ps, s, 0.5)
        return [((vs, ps), dict(items), sc) for (vs, ps, items), sc in out.items()]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--sample', action='append', required=True, help="a short play's Renut pipeline list")
    ap.add_argument('--table', required=True, help="the port's shader table source (shader_cache_*.cpp)")
    ap.add_argument('--glsl', required=True, help="the port's translated GLSL (vs_/ps_HASH.glsl)")
    ap.add_argument('--out', required=True)
    ap.add_argument('--neighbours', type=int, default=10)
    ap.add_argument('--min-score', type=float, default=0.0,
                    help='records scored under this left out (0: every one; each line has its score)')
    ap.add_argument('--vs-pairings', type=int, default=24,
                    help='pixel input sets a vertex shader no sample record has is paired with')
    ap.add_argument('--no-extra-for-seen', action='store_true',
                    help='no predicted draw states for the pixel shaders the sample drew (only the ones it did not)')
    ap.add_argument('--bool-swaps', type=int, default=0,
                    help="the sample's N most common boolean-constant vectors swapped into every known record (0: none)")
    ap.add_argument('--pairs', help='port 2013: a file of known pairings, a line each: VS PS (their hashes; predict_pairs)')
    ap.add_argument('--bool-independent', default='',
                    help='boolean constants that combine freely (e.g. 1132-1140): every combination for the sample\'s records')
    ap.add_argument('--no-twins', action='store_true',
                    help='without the records with one word changed (port 1983)')
    a = ap.parse_args()
    group = []
    for part in filter(None, a.bool_independent.split(',')):
        lo, _, hi = part.partition('-')
        group += range(int(lo), int(hi or lo) + 1)
    pipes = []
    for path in a.sample:
        pipes += dvc.read_list(path, False, (), primary_only=True)
    p = Predictor(read_table(a.table), a.glsl, a.neighbours, vs_groups=a.vs_pairings)
    p.fit(pipes)
    pred = p.predict(not a.no_extra_for_seen, a.min_score)
    if a.pairs:
        pred = p.predict_pairs(pred, p.read_pairs(a.pairs))
    if a.bool_swaps or group:
        extra = p.predict_bools(pipes, pred, a.bool_swaps, group)
        print(f'deko3d_variant_predict: {len(extra)} pipelines with other boolean constants (score 0.01)')
        pred += extra
    if not a.no_twins:
        extra = [x for x in p.predict_twins(pipes, pred) if x[2] >= a.min_score]
        print(f'deko3d_variant_predict: {len(extra)} pipelines with one word changed')
        pred += extra
    with open(a.out, 'w', encoding='utf-8', newline='\n') as f:
        for (vs, ps), spec, sc in pred:
            f.write(f'vs {vs} ps {ps} score={sc:.4f} ' + ' '.join(f'{k}={v}' for k, v in sorted(spec.items())) + '\n')
    print(f'deko3d_variant_predict: sample {len(pipes)} records ({len(p.seen)} pixel shaders drawn of '
          f'{len(p.candidates())}); {len(pred)} pipelines predicted -> {a.out}')


if __name__ == '__main__':
    main()

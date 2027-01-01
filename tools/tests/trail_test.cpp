// Port 779 (2026-12-14): rex::trail::Follower (sdk/include/rex/trail.h), which keeps the place in a game thread's last round and says
// what comes next. A thread that visits objects in rounds is played here, and each visit is looked up among the lines asked for
// before it. Part 1: the same round again. 2: a tenth gone and a tenth new each round. 3: blocks in another order. 4: 60 rounds (the
// ring wraps nine times) and the count of entries over 2^32. 5: the helper stands still, for a fifth of a round each round, and for two
// and a half rings once. 6: a ring nobody writes. 7: it never writes the ring.
// Port 787, fans: 8: an object's entry brings all the lines of its fan, at each of the four places an object can have in its line, and no other line.
// 9: no more lines than `lines` are on their way. 10: FanRows: places in one line count once, too many lines or too far away are refused; an entry
// of a fan nobody gave is passed over.
// Port 790: 11: without fans a shorter loop asks (its table fetched early): the same lines in the same order as the general one, over rounds that change.
// Port 801: 13: the short write's wrap (store, advance by 4, bit 19 cleared) on a ring on a megabyte walks the same places as the old one's
// (low 19 bits of the next place) and never leaves the ring.
// Port 1481: 14: the follower asks for the same lines in the same order, takes as many entries and counts the same as the one before that port
// (kept here as `Before`), over 120 random games: rounds that change, repeat within themselves or jump, looks and asks of any size, places ahead,
// fans or none, a helper that sleeps (over a ring, too), the ring's and the count's end.
// Port 1513: 15: RingAhead names the lines of the ring the asks will read, each about once and before the look that reads it.
// Port 1514: 16: the helper's limit holds whatever it would use, a helper below it is never held back, and a follower that asked for nothing for
// a while asks from where the thread is, not from where it stopped.
// Batch 10, 5452: 17: a ring of addresses (any byte of the line, another one each visit or mostly the same) is followed as the ring of their lines: the
// same asks in the same order, the same counts, the same lines of the ring fetched, over 150 random games; in some, lines share their low 16 bits,
// and every third goes in turns (port 1847).
// Port 1847: 18: AskBatches names the lines AskLines names, in its order, and leaves the same behind it, whatever the budgets are; Look follows as
// Follow does, keeps to its budgets, and in a round that stays the same asks for exactly the lines Step asks for.
// Port 1900: 21: the patient limit: it holds, the first thread gets nearly all there is, and the others come back behind a whole second below it; a
// follower whose thread went on without it (for a moment, for rounds, for rings, over the count's end) knows its place in the last round again within a
// few hundred entries, asks for what comes next there and for no line that does not; it forgets nothing it had when nothing was written.
// Port 1901: 22: a follower that asks at another place only once its thread has been there for a while, and once for each piece (`once`): where the round stays
// the same it asks for the same lines in the same order as without; where objects come, go and stand in two lists it asks for fewer, a larger share of them
// comes, and no fewer of the lines the thread comes to were asked for; it asks at a new place at once after a look at very many entries.
// Port 792: 12: the judge's phases (each pair has one of each, the order turns), its median, and its verdicts; and the follower without asks keeps
// the same place as with them.
//
//   clang++ -std=c++23 -O2 -Isdk/include tools/tests/trail_test.cpp -o trail_test && ./trail_test
#include <rex/trail.h>

#include <algorithm>
#include <array>
#include <cstdio>
#include <cstring>
#include <memory>
#include <random>
#include <unordered_map>
#include <vector>

using namespace rex::trail;

// Port 1481 (2026-12-27): the Follower as it was before it (one entry at a time), for part 14.
class Before {
 public:
  Before() {  // (an empty word stands for another time than before port 1481: the same here)
    for (uint32_t i = 0; i < 1u << kRecentBits; ++i) recent_[i] = uint16_t((0u - i & 63) << 10);
  }
  uint32_t ahead = 1500, near = 32, lines = 2000;
  struct Counts {
    uint64_t entries = 0, same = 0, found = 0, lost = 0, asked = 0, late = 0;
  } counts;
  const Fan* fans = nullptr;
  uint32_t rows = 0;
  void Start(const uint32_t* ring, uint32_t first = kSize) { ring_ = ring, n_ = first; }
  template <class Ask>
  uint32_t Step(uint32_t end, uint32_t most, uint32_t asks, Ask&& ask, bool* left = nullptr) {
    const uint32_t* const ring = ring_;
    uint32_t n = n_;
    const uint32_t there = (end - n) & kMask, took = there < most ? there : most;
    if (on_ && n - r_ >= kKeep) on_ = false;
    for (uint32_t k = 0; k < took;) {
      if (on_) {
        uint32_t r = r_;
        const uint32_t from = k;
        while (k < took) {
          const uint32_t e = ring[n & kMask];
          if (r == n || ring[r & kMask] != e) break;
          if (!(n & 7)) Found(e, n);
          ++r, ++n, ++k;
        }
        counts.same += k - from;
        r_ = r;
        if (k == took) break;
      }
      Place(ring[n & kMask], n);
      ++n, ++k;
    }
    n_ = n;
    counts.entries += took;
    bool more = took < there;
    if (on_) {
      uint32_t to = r_ + ahead, at = asked_;
      if (int32_t(to - n) > 0) to = n;
      if (int32_t(at - (r_ + near)) < 0 || int32_t(at - r_) > int32_t(4 * ahead)) at = r_ + near;
      const uint32_t age = n >> kAgeBits & 63;
      if (!rows) {
        for (; int32_t(to - at) > 0; ++at) {
          if (!asks) {
            more = true;
            break;
          }
          __builtin_prefetch(&recent_[Hash(ring[(at + kEarly) & kMask], kRecentBits)], 1, 3);
          const uint32_t line = ring[at & kMask];
          if (line > kLine) continue;
          if (Recent(line, age)) continue;
          ++counts.asked;
          --asks;
          ask(line);
        }
        asked_ = at;
        if (left) *left = more;
        return took;
      }
      const bool known = int32_t(at - r_) > 0 && at - r_ < kPlaces && asked_ == at;
      const uint32_t arrived = known ? upto_[r_ & (kPlaces - 1)] : sum_;
      while (int32_t(to - at) > 0 && sum_ - arrived < lines) {
        if (!asks) {
          more = true;
          break;
        }
        upto_[at & (kPlaces - 1)] = sum_;
        const uint32_t e = ring[at++ & kMask], c = e >> 26;
        const auto want = [&](uint32_t line) {
          if (Recent(line, age)) return;
          ++counts.asked;
          ++sum_;
          if (asks) --asks;
          ask(line);
        };
        if (!c) {
          want(e & kLine);
        } else if (c <= rows) {
          const Fan& f = fans[c - 1];
          for (uint32_t k = 0; k < f.count; ++k) want((e + uint32_t(int32_t(f.line[k]))) & kLine);
        }
      }
      asked_ = at;
    }
    if (left) *left = more;
    return took;
  }
 private:
  static constexpr uint32_t kAgeBits = 10, kRecentAges = 8, kEarly = 12;
  const uint32_t* ring_ = nullptr;
  uint32_t n_ = kSize, r_ = 0, asked_ = 0;
  static constexpr uint32_t kPlaces = 8192;
  uint32_t sum_ = 0, upto_[kPlaces]{};
  bool on_ = false;
  uint32_t found_[1u << kFoundBits]{};
  uint16_t recent_[1u << kRecentBits]{};
  static uint32_t Hash(uint32_t e, uint32_t bits) { return (e * 0x9E3779B1u) >> (32 - bits); }
  static uint32_t Tag(uint32_t e) { return (e * 0x9E3779B1u) << kFoundBits & ~kMask; }
  void Found(uint32_t e, uint32_t n) { found_[Hash(e, kFoundBits)] = Tag(e) | (n & kMask); }
  bool Recent(uint32_t line, uint32_t age) {
    const uint32_t h = line * 0x9E3779B1u, tag = h >> (32 - kRecentBits - 10) & 0x3FF;
    uint16_t& q = recent_[h >> (32 - kRecentBits)];
    if ((q & 0x3FFu) == tag && ((age - (q >> 10)) & 63) < kRecentAges) return true;
    q = uint16_t(tag | age << 10);
    return false;
  }
  [[gnu::noinline]] void Place(uint32_t e, uint32_t n) {
    bool same = false;
    if (on_) {
      for (uint32_t d = 1; d < 16 && r_ + d - n > kSize; ++d) {
        if (ring_[(r_ + d) & kMask] == e) {
          r_ += d + 1;
          same = true;
          break;
        }
      }
    }
    if (same) {
      ++counts.same;
    } else if (const uint32_t f = found_[Hash(e, kFoundBits)], age = (n - f) & kMask; (f & ~kMask) == Tag(e) && age > 64 && age < kKeep && ring_[f & kMask] == e) {
      r_ = n - age + 1;
      on_ = true;
      ++counts.found;
    } else {
      ++counts.lost;
    }
    if (!same || !(n & 7)) Found(e, n);
  }
};

int failures = 0;

struct Game {
  std::vector<uint32_t> ring = std::vector<uint32_t>(kSize);
  std::unique_ptr<Follower> f = std::make_unique<Follower>();
  uint32_t w;
  std::unordered_map<uint32_t, uint32_t> asked;  // line -> the visit at which it was asked for
  uint32_t visits = 0, hit = 0, lines = 0;
  explicit Game(uint32_t first = kSize) : w(first) { f->Start(ring.data(), first); }
  void Help(uint32_t most = 64) {
    bool left = true;
    while (left) {
      f->Step(w & kMask, most, 48, [&](uint32_t line) { asked[line] = visits; ++lines; }, &left);
    }
  }
  void Visit(uint32_t line) {
    ++visits;
    const auto i = asked.find(line);
    hit += i != asked.end() && visits - i->second < 8192;  // (as long as the follower takes a line to be there)
    ring[w++ & kMask] = line;
  }
  double Round(const std::vector<uint32_t>& lines, uint32_t every = 5) {
    const uint32_t v = visits, h = hit;
    for (size_t k = 0; k < lines.size(); ++k) {
      Visit(lines[k]);
      if (every && k % every == 0) Help();
    }
    return 100.0 * (hit - h) / (visits - v);
  }
};

void Want(const char* what, double got, double least) {
  std::printf("  %-46s %6.1f %% (at least %.0f)\n", what, got, least);
  if (got < least) ++failures;
}

int main() {
  std::mt19937 rng(779);
  const auto Line = [&] { return 1 + rng() % (kLine - 1); };
  std::vector<uint32_t> round(20000);
  for (uint32_t& l : round) l = Line();
  for (size_t k = 100; k < round.size(); k += 7) round[k] = round[k - 1 - rng() % 90];  // lines that come twice

  {
    Game g;
    Want("1: the first round (nothing to know yet)", g.Round(round), 0);
    Want("1: the second", g.Round(round), 97);
    Want("1: the third", g.Round(round), 97);
  }
  {
    Game g;
    auto now = round;
    g.Round(now);
    double sum = 0;
    for (int r = 0; r < 10; ++r) {
      std::vector<uint32_t> next;
      for (const uint32_t l : now) {
        if (rng() % 10 == 0) continue;
        next.push_back(l);
        if (rng() % 10 == 0) next.push_back(Line());
      }
      now = next;
      sum += g.Round(now);
    }
    Want("2: a tenth gone, a tenth new, each round", sum / 10, 80);
  }
  {
    Game g;
    g.Round(round);
    double sum = 0;
    for (int r = 0; r < 10; ++r) {
      std::vector<std::vector<uint32_t>> blocks;
      for (size_t k = 0; k < round.size(); k += 1000) blocks.emplace_back(round.begin() + k, round.begin() + std::min(round.size(), k + 1000));
      std::shuffle(blocks.begin(), blocks.end(), rng);
      std::vector<uint32_t> next;
      for (const auto& b : blocks) next.insert(next.end(), b.begin(), b.end());
      sum += g.Round(next);
    }
    Want("3: blocks of 1,000 in another order each round", sum / 10, 85);
  }
  for (const uint32_t first : {kSize, 0xFFFF0000u}) {
    Game g(first);
    g.Round(round);
    double least = 100;
    for (int r = 0; r < 60; ++r) least = std::min(least, g.Round(round));
    Want(first == kSize ? "4: 60 rounds, the worst" : "4: 60 rounds over the count's end, the worst", least, 97);
  }
  {
    Game g;
    g.Round(round);
    double sum = 0;
    for (int r = 0; r < 10; ++r) {
      const uint32_t h = g.hit;
      const size_t away = rng() % 16000;
      for (size_t k = 0; k < round.size(); ++k) {
        g.Visit(round[k]);
        if (k % 5 == 0 && (k < away || k >= away + 4000)) g.Help();
      }
      sum += 100.0 * (g.hit - h) / round.size();
    }
    Want("5: away for a fifth of each round", sum / 10, 76);
    for (int r = 0; r < 16; ++r) g.Round(round, 0);  // 320,000 visits without the helper
    g.Help();
    Want("5: after two and a half rings without it", g.Round(round), 97);
  }
  {
    Game g;
    if (g.f->Step(g.w & kMask, 1000, 48, [](uint32_t) { ++failures; })) ++failures;
  }
  {
    Game g;
    uint32_t wrong = 0;
    std::vector<uint32_t> copy(kSize);
    for (int r = 0; r < 12; ++r)
      for (size_t k = 0; k < round.size(); ++k) {
        g.Visit(round[k]);
        copy[(g.w - 1) & kMask] = round[k];
        if (k % 3000 == 0) {
          for (uint32_t d = 1; d <= 2500; ++d) wrong += g.ring[(g.w - d) & kMask] != copy[(g.w - d) & kMask];
          g.Help();
        }
      }
    if (wrong) ++failures;
    std::printf("  7: entries changed: %u\n", wrong);
  }
  {
    const int offsets[] = {0, 12, 100, 304, 1500, 1508, -8};
    static Fan rows[8];
    if (!FanRows(offsets, 7, rows) || !FanRows(offsets + 4, 1, rows + 4)) ++failures;
    std::vector<uint32_t> objects(6000);
    for (uint32_t& o : objects) o = 0xA0010000u + 16 * (rng() % 0x3000000u);
    Game g;
    g.f->fans = rows, g.f->rows = 8;
    uint64_t wanted = 0, there = 0, stray = 0;
    for (int r = 0; r < 4; ++r) {
      for (size_t k = 0; k < objects.size(); ++k) {
        const uint32_t o = objects[k], fan = k % 3 == 0;
        if (r == 3) {
          for (int i = fan ? 4 : 0; i < (fan ? 5 : 7); ++i) {
            const auto at = g.asked.find((o + uint32_t(offsets[i])) >> 6);
            ++wanted, there += at != g.asked.end() && g.visits - at->second < 5000;  // in this round, not in the last
          }
        }
        ++g.visits;
        g.ring[g.w++ & kMask] = FanEntry(o, fan);
        if (k % 5 == 0) g.Help();
      }
      if (r == 2) {
        std::unordered_map<uint32_t, bool> own;
        for (size_t k = 0; k < objects.size(); ++k)
          for (int i = k % 3 == 0 ? 4 : 0; i < (k % 3 == 0 ? 5 : 7); ++i) own[(objects[k] + uint32_t(offsets[i])) >> 6] = true;
        for (const auto& [line, when] : g.asked) stray += !own.count(line);
      }
    }
    Want("8: an object's places, asked for before it came", 100.0 * there / wanted, 97);
    std::printf("  8: lines of no object's fan: %llu\n", (unsigned long long)stray);
    if (stray) ++failures;
  }
  {
    int offsets[12];
    for (int i = 0; i < 12; ++i) offsets[i] = 64 * i;
    static Fan rows[4];
    if (!FanRows(offsets, 12, rows)) ++failures;
    Game g;
    g.f->fans = rows, g.f->rows = 4, g.f->lines = 600;
    std::vector<uint32_t> objects(3000);
    for (uint32_t& o : objects) o = 0xA0010000u + 1024 * (rng() % 0xC0000u);
    uint32_t most = 0;
    for (int r = 0; r < 3; ++r)
      for (size_t k = 0; k < objects.size(); ++k) {
        g.ring[g.w++ & kMask] = FanEntry(objects[k], 0);
        if (k % 5) continue;
        g.Help();
        // asked for, and not come to: an entry brings twelve lines
        if (r == 2 && k > 100) {
          uint32_t open = 0;
          for (size_t d = k + 1; d < std::min(k + 400, objects.size()); ++d) open += g.asked.count(objects[d] >> 6) ? 12 : 0;
          most = std::max(most, open);
          g.asked.erase(objects[k] >> 6);
        }
        if (r == 1 && k + 5 >= objects.size()) g.asked.clear();
      }
    std::printf("  9: lines on their way at most: %u (allowed 600, and what one entry brings)\n", most);
    if (most > 660 || most < 500) ++failures;
  }
  {
    Fan rows[4];
    int many[16], far[] = {8200}, back[] = {-8300}, same[] = {4, 60, 8, 20};
    for (int i = 0; i < 16; ++i) many[i] = 64 * i;
    const bool refused = !FanRows(many, 16, rows) && !FanRows(far, 1, rows) && !FanRows(back, 1, rows);
    const bool once = FanRows(same, 4, rows) && rows[0].count == 1 && rows[1].count == 2;
    Game g;  // no fans given: the entries are nothing
    for (int r = 0; r < 3; ++r)
      for (uint32_t k = 0; k < 3000; ++k) {
        g.ring[g.w++ & kMask] = FanEntry(0xA0000000u + 4096 * k, 2);
        if (k % 5 == 0) g.Help();
      }
    if (!refused || !once || g.lines) ++failures;
    std::printf("  10: refused %d, one line once %d, lines asked for without a fan %u\n", refused, once, g.lines);
  }
  {
    auto ring = std::make_unique<uint32_t[]>(kSize);
    auto plain = std::make_unique<Follower>(), general = std::make_unique<Follower>();
    Fan rows[4];
    const int one[] = {0};
    FanRows(one, 1, rows);
    general->fans = rows, general->rows = 4, general->lines = 1u << 30;
    for (Follower* f : {plain.get(), general.get()}) f->Start(ring.get());
    std::vector<uint32_t> round(20000), a, b;
    for (uint32_t& l : round) l = rng() % 30000;  // (lines that come again within a round, too)
    uint32_t w = 0;
    size_t asked = 0;
    int differ = 0;
    for (int r = 0; r < 12; ++r) {
      for (size_t k = 0; k < round.size(); ++k) {
        ring[w++ & kMask] = rng() % 40 ? round[k] : rng() % 30000;
        if (rng() % 50) continue;
        bool left_a = false, left_b = false;
        do {
          a.clear(), b.clear();
          const uint32_t ta = plain->Step(w & kMask, 1024, 256, [&](uint32_t l) { a.push_back(l); }, &left_a);
          const uint32_t tb = general->Step(w & kMask, 1024, 256, [&](uint32_t l) { b.push_back(l); }, &left_b);
          asked += a.size();
          if (a != b || ta != tb || left_a != left_b) ++differ;
        } while (left_a && left_b);
      }
      for (int k = 0; k < 600; ++k) round[rng() % round.size()] = rng() % 30000;
    }
    std::printf("  11: %zu lines asked for, %d looks that differ from the general loop's\n", asked, differ);
    if (differ || asked < 50000) ++failures;
  }
  {  // 12: the judge (port 792)
    int bad = 0;
    for (uint32_t p = 0; p < 64; p += 2) bad += Judge::Asking(p) == Judge::Asking(p + 1);  // one of each in a pair
    bad += !(Judge::Asking(0) && !Judge::Asking(1) && !Judge::Asking(2) && Judge::Asking(3) && Judge::Asking(4));
    const float odd[] = {1.05f, 0.90f, 0.97f}, even[] = {0.80f, 1.20f, 0.95f, 0.99f}, one[] = {0.9f};
    bad += Judge::Median(odd, 3) != 0.97f;
    bad += std::abs(Judge::Median(even, 4) - 0.97f) > 1e-6f;
    bad += Judge::Median(one, 0) != 1.0f;
    bad += Judge::Keep(odd, 3, 2, 0.01) != 1;   // 0.97: 3 % less, 1 % wanted
    bad += Judge::Keep(odd, 3, 2, 0.05) != 0;   // 5 % wanted
    bad += Judge::Keep(odd, 3, 4, 0.01) != -1;  // too few pairs
    bad += Judge::Keep(odd, 0, 0, 0.01) != -1;  // none at all
    const float pgr3[] = {1.025f, 1.02f, 1.03f, 0.99f, 1.024f, 1.021f}, katamari[] = {0.92f, 0.91f, 0.95f, 1.01f, 0.90f, 0.93f};
    bad += Judge::Keep(pgr3, 6, 3, 0.01) != 0;
    bad += Judge::Keep(katamari, 6, 3, 0.01) != 1;
    float many[80];
    for (int i = 0; i < 80; ++i) many[i] = i < 64 ? 0.9f : 2.0f;  // only the first 64 count
    bad += Judge::Median(many, 80) != 0.9f;
    // Judge::Worth (2026-12-16): Beautiful Katamari's main thread (a fifth of a core, 6.9 % saved) is worth more than a pool thread as busy
    // and never judged, and that more than one judged at 1 %; the followed third; the clamps; no prior: share alone
    const double main_t = Judge::Worth(0.20, 0.069f, false, 0.03), pool_new = Judge::Worth(0.22, -1.0f, false, 0.03),
                 pool_1 = Judge::Worth(0.25, 0.01f, true, 0.03);
    bad += !(main_t > pool_new && pool_new > pool_1);
    bad += std::abs(Judge::Worth(0.2, -1.0f, true, 0.03) - 0.2 * 1.33) > 1e-12;
    bad += std::abs(Judge::Worth(0.2, 0.0f, false, 0.03) - 0.02) > 1e-12;   // nothing saved: a tenth
    bad += std::abs(Judge::Worth(0.2, 0.5f, false, 0.03) - 0.8) > 1e-12;    // at most four times
    bad += std::abs(Judge::Worth(0.2, 0.05f, false, 0.0) - 0.2) > 1e-12;     // no prior: the share
    // without the asks the follower keeps the same place: the next asking look asks for the same lines as one that asked throughout
    std::vector<uint32_t> ring(kSize);
    auto a = std::make_unique<Follower>(), b = std::make_unique<Follower>();
    a->Start(ring.data()), b->Start(ring.data());
    std::mt19937 rng(12);
    std::vector<uint32_t> round(30000), la, lb;
    for (uint32_t& l : round) l = rng() % 50000;
    uint32_t w = 0;
    int differ = 0;
    for (int r = 0; r < 10; ++r) {
      for (size_t k = 0; k < round.size(); ++k) {
        ring[w++ & kMask] = round[k];
        if (k % 300) continue;
        const bool quiet = r >= 3 && r < 6;  // b: three rounds without asks
        bool left_a = false, left_b = false;
        do {
          la.clear(), lb.clear();
          a->Step(w & kMask, 1024, 256, [&](uint32_t l) { la.push_back(l); }, &left_a);
          if (quiet) b->Step(w & kMask, 1024, 256, [](uint32_t) {}, &left_b);
          else b->Step(w & kMask, 1024, 256, [&](uint32_t l) { lb.push_back(l); }, &left_b);
          if (!quiet && r >= 6 && la != lb) ++differ;
        } while (left_a || left_b);
      }
    }
    std::printf("  12: the judge's phases, medians and verdicts: %d wrong; after rounds without asks, %d looks that differ\n", bad, differ);
    if (bad || differ) ++failures;
  }
  {
    // 13: three rings at megabyte places, each walked three times round from its start, and from a place in its middle
    int bad = 0;
    for (const uint64_t ring : {uint64_t(0x80000000ull), uint64_t(0x7f12300000ull), uint64_t(0x100000ull)}) {
      for (const uint64_t from : {ring, ring + 4 * 77777}) {
        uint64_t p = from, q = from;
        for (uint32_t k = 0; k < 3 * kSize; ++k) {
          p = (p + 4) & ~(uint64_t(1) << 19);                          // the short write: str [p], #4 then and
          q = (q & ~uint64_t(0x7FFFF)) | ((q + 4) & uint64_t(0x7FFFF));  // the old one: add then bfi #0, #19
          if (p != q || p < ring || p >= ring + 4ull * kSize) ++bad;
        }
      }
    }
    std::printf("  13: the short write's wrap on rings on a megabyte: %d places wrong\n", bad);
    if (bad) ++failures;
  }
  {
    std::mt19937 rng(1481);
    int differ = 0;
    size_t asked = 0, entries = 0, found = 0;
    static Fan rows[8];
    const int offsets[] = {0, 12, 100, 304, 1500, 1508, -8};
    FanRows(offsets, 7, rows), FanRows(offsets + 4, 1, rows + 4);
    for (int game = 0; game < 120; ++game) {
      const uint32_t first = game % 3 ? kSize + rng() % kSize : 0u - rng() % 60000;
      std::vector<uint32_t> ring(kSize), round(200 + rng() % 12000), la, lb;
      auto a = std::make_unique<Follower>();
      auto b = std::make_unique<Before>();
      a->Start(ring.data(), first), b->Start(ring.data(), first);
      a->ahead = b->ahead = 16 + rng() % 4000, a->near = b->near = game % 4 ? 32 : rng() % 100, a->lines = b->lines = 64 + rng() % 4000;
      const bool fans = game % 5 == 0;
      if (fans) a->fans = b->fans = rows, a->rows = b->rows = 8;
      const uint32_t kinds = game % 2 ? 0x3FFFFFF : 300 + rng() % 30000;
      const auto Entry = [&] {
        const uint32_t line = 1 + rng() % kinds;
        return fans || rng() % 500 == 0 ? line | (rng() % 10) << 26 : line;
      };
      for (uint32_t& e : round) e = Entry();
      const uint32_t change = 5 + rng() % 200, most = 1 + rng() % 1500, asks = 1 + rng() % 300, every = 1 + rng() % 60;
      uint32_t w = first;
      for (int r = 0; r < 12; ++r) {
        for (size_t k = 0; k < round.size(); ++k) {
          if (rng() % change == 0) {
            if (rng() % 4 == 0) k = rng() % round.size();                                // elsewhere in the round
            else if (rng() % 2) k = std::min(round.size() - 1, k + rng() % 20);          // some are gone
            else round[k] = Entry();
          }
          ring[w++ & kMask] = round[k];
          if (rng() % every) continue;
          if (rng() % 3000 == 0) for (uint32_t d = rng() % (3 * kSize); d; --d) ring[w++ & kMask] = round[d % round.size()];  // the helper was away
          bool left_a = true, left_b = true;
          for (int look = 0; look < 1 + int(rng() % 3) && left_a; ++look) {
            la.clear(), lb.clear();
            const uint32_t ta = a->Step(w & kMask, most, asks, [&](uint32_t l) { la.push_back(l); }, &left_a);
            const uint32_t tb = b->Step(w & kMask, most, asks, [&](uint32_t l) { lb.push_back(l); }, &left_b);
            asked += la.size();
            b->counts.late = a->counts.late;  // (port 1853: counted since)
            if (la != lb || ta != tb || left_a != left_b || std::memcmp(&a->counts, &b->counts, sizeof(a->counts))) ++differ;
          }
        }
      }
      entries += a->counts.entries, found += a->counts.found;
    }
    std::printf("  14: %zu entries, %zu found again, %zu lines asked for, %d looks that differ from those before port 1481\n", entries, found, asked, differ);
    if (differ || asked < 1000000 || found < 1000) ++failures;
  }
  {  // 15
    std::vector<uint32_t> ring(kSize, 0);
    auto f = std::make_unique<Follower>();
    f->Start(ring.data());
    std::mt19937 rng(15);
    std::vector<uint32_t> round(30000);
    for (uint32_t& e : round) e = 0x2800000 + rng() % 9000;
    std::vector<int> fetched(kSize / 16, 0);  // by the ring's line: the look that fetched it, since the writer was there
    size_t read = 0, ready = 0, fetches = 0;
    uint32_t w = 0;
    int look = 0;
    const auto at = [&] {  // how far the asks have come
      uint32_t place = 0;
      place = f->Asked() & kMask;
      return place;
    };
    for (int r = 0; r < 14; ++r)
      for (size_t k = 0; k < round.size();) {
        for (uint32_t n = 40 + rng() % 200; n && k < round.size(); --n, ++w) ring[w & kMask] = round[k++], fetched[(w & kMask) / 16] = 0;
        ++look;
        if (r > 8 && rng() % 20 == 0) k = rng() % round.size();  // elsewhere in the round
        const uint32_t from = at();
        f->Step(w & kMask, 1024, 256, [](uint32_t) {});
        const uint32_t to = at();
        if (r > 2 && from != ~0u && to != ~0u && ((to - from) & kMask) < 2000)
          for (uint32_t i = from; i != to; i = (i + 1) & kMask)
            if (!(i & 15) && r < 9) ++read, ready += fetched[i / 16] && fetched[i / 16] < look;
        f->RingAhead(256, [&](const uint32_t* word) {
          if (word < ring.data() || word >= ring.data() + kSize || ((uint32_t(word - ring.data()) - to) & kMask) > 256 + 15) ++failures;
          if (r > 2 && r < 9) ++fetches;
          fetched[(word - ring.data()) / 16] = look;
        });
      }
    std::printf("  15: %zu lines of the ring read by the asks, %.1f %% fetched in an earlier look; %.2f fetches a line\n", read, 100.0 * ready / read,
                double(fetches) / read);
    if (read < 10000 || ready < read * 99 / 100 || fetches > read * 11 / 10) ++failures;
    auto none = std::make_unique<Follower>();  // no place in a last round: nothing to fetch
    none->Start(ring.data());
    none->RingAhead(256, [&](const uint32_t*) { ++failures; });
  }
  {  // 16
    // per cent of a core with all asks, with the first thread's alone, with none; what is wanted of the mean and of the worst second
    const auto play = [&](uint32_t all, uint32_t first, uint32_t none, uint32_t pct, double least, double most, double worst_most) {
      Limit limit;
      uint64_t now = 100, cpu = 9, used = 0;
      limit.Begin(now, cpu);
      uint32_t last[10]{}, in = 0, worst = 0, steps[3]{};
      for (int part = 0; part < 5000; ++part) {
        ++steps[limit.step];
        const uint32_t u = 10 * (limit.Asks(false) ? all : limit.Asks(true) ? first : none);
        in += u - last[part % 10], last[part % 10] = u, used += u, now += 1000, cpu += u;
        if (part >= 20) worst = std::max(worst, in);
        limit.Part(now, cpu, pct);
      }
      const double mean = double(used) / 50000;
      std::printf("  16: %u / %u / %u %% of a core, limit %u: %.2f %% used, the worst second %.1f %%; all asks %u, one thread's %u, none %u parts\n", all, first, none, pct,
                  mean, worst / 100.0, steps[0], steps[1], steps[2]);
      if (mean < least || mean > most || worst / 100.0 > worst_most) ++failures;
    };
    play(8, 6, 4, 9, 8, 8, 8);
    play(9, 6, 4, 9, 9, 9, 9);
    play(14, 10, 6, 9, 7.5, 9.6, 11);
    play(20, 15, 8, 9, 8, 10.5, 13);
    play(14, 7, 5, 9, 7.5, 9.6, 11);
    play(30, 25, 20, 0, 30, 30, 30);
    Limit limit;  // step by step
    limit.Begin(0, 0);
    const auto asks = [&](uint64_t now, uint64_t cpu) {
      limit.Part(now, cpu, 9);
      return int(limit.Asks(true)) * 2 + int(limit.Asks(false));
    };
    if (asks(1000, 90) != 3 || asks(2000, 400) != 2 || asks(3000, 400) != 0 || asks(4000, 400) != 0) ++failures;
    if (asks(14000, 400) != 2 || asks(15000, 400) != 3 || asks(16000, 400) != 3) ++failures;
    std::vector<uint32_t> ring(kSize, 0);
    auto f = std::make_unique<Follower>();
    f->Start(ring.data());
    uint32_t w = 0, asked = 0;
    std::vector<uint32_t> lines;
    for (int r = 0; r < 5; ++r)
      for (uint32_t k = 0; k < 20000; ++k) {
        ring[w++ & kMask] = 0x2800000 + k;
        if (k % 100 != 99) continue;
        bool left;
        f->Follow(w & kMask, 1024, &left);
        if (r == 3 && k > 5000 && k < 15000) continue;  // held back
        lines.clear();
        f->AskAhead(256, [&](uint32_t l) { lines.push_back(l); });
        if (r == 3 && k == 15099) {  // (k is the 100th behind the last one held back)
          asked = uint32_t(lines.size());
          for (uint32_t l : lines)
            if (l < 0x2800000 + k || l > 0x2800000 + k + 1501) ++failures;
        }
      }
    if (!asked) ++failures;
  }
  {  // 17
    std::mt19937 rng(5452);
    int differ = 0, plain = 0;
    size_t asked = 0, entries = 0, found = 0, other = 0;
    for (int game = 0; game < 150; ++game) {
      const uint32_t first = game % 3 ? kSize + rng() % kSize : 0u - rng() % 60000;
      std::vector<uint32_t> ra(kSize), rb(kSize), round(200 + rng() % 12000), bytes(round.size()), la, lb;
      std::vector<size_t> fa, fb;
      auto a = std::make_unique<Follower>(), b = std::make_unique<Follower>();
      a->addresses = true;
      a->Start(ra.data(), first), b->Start(rb.data(), first);
      a->ahead = b->ahead = 16 + rng() % 4000, a->near = b->near = game % 4 ? 32 : rng() % 100;
      a->step = b->step = game % 3 == 2 ? 1 + rng() % 40 : 0;  // (port 1847: in turns, by Look)
      const auto Takes = [](Follower& f, std::vector<uint32_t>& l, uint32_t end, uint32_t most, uint32_t asks, bool* left) {
        const auto Ask = [&](uint32_t line) { l.push_back(line); };
        return f.step ? f.Look(end, most, asks, Ask, left) : f.Step(end, most, asks, Ask, left);
      };
      const uint32_t kinds = game % 2 ? 0x3FFFFFF : 300 + rng() % 30000, apart = game % 7 ? 1 : 65536, move = game % 3 ? 50 : 1;
      const auto Entry = [&] { return apart == 1 ? 1 + rng() % kinds : (rng() % 1000) * apart + rng() % 3; };
      for (size_t k = 0; k < round.size(); ++k) round[k] = Entry(), bytes[k] = rng() % 64;
      const uint32_t change = 5 + rng() % 200, most = 1 + rng() % 1500, asks = 1 + rng() % 300, every = 1 + rng() % 60;
      uint32_t w = first;
      const auto Write = [&](size_t k) {
        if (rng() % move == 0) bytes[k] = rng() % 64;
        ra[w & kMask] = round[k] << 6 | bytes[k], rb[w++ & kMask] = round[k];
      };
      for (int r = 0; r < 12; ++r) {
        for (size_t k = 0; k < round.size(); ++k) {
          if (rng() % change == 0) {
            if (rng() % 4 == 0) k = rng() % round.size();                        // elsewhere in the round
            else if (rng() % 2) k = std::min(round.size() - 1, k + rng() % 20);  // some are gone
            else round[k] = Entry();
          }
          Write(k);
          if (rng() % every) continue;
          if (rng() % 3000 == 0) for (uint32_t d = rng() % (3 * kSize); d; --d) Write(d % round.size());  // the helper was away
          bool left_a = true, left_b = true;
          for (int look = 0; look < 1 + int(rng() % 3) && left_a; ++look) {
            la.clear(), lb.clear(), fa.clear(), fb.clear();
            const uint32_t ta = Takes(*a, la, w & kMask, most, asks, &left_a);
            const uint32_t tb = Takes(*b, lb, w & kMask, most, asks, &left_b);
            a->RingAhead(256, [&](const uint32_t* p) { fa.push_back(size_t(p - ra.data())); });
            b->RingAhead(256, [&](const uint32_t* p) { fb.push_back(size_t(p - rb.data())); });
            asked += la.size();
            if (la != lb || fa != fb || ta != tb || left_a != left_b || a->Asked() != b->Asked() || std::memcmp(&a->counts, &b->counts, sizeof(a->counts))) ++differ;
          }
        }
      }
      entries += a->counts.entries, found += a->counts.found;
      for (uint32_t k = 0; k < kSize; ++k) other += ra[k] & 63 && ra[k] >> 6 == rb[k];
      // and the same addresses read as lines are not the same game (the test sees a difference where there is one)
      if (game % 30 == 1) {
        auto c = std::make_unique<Follower>();
        c->Start(ra.data(), first);
        std::vector<uint32_t> lc;
        bool left;
        c->step = a->step;
        Takes(*c, lc, w & kMask, most, asks, &left);
        plain += c->counts.same == a->counts.same && lc == la;
      }
    }
    std::printf("  17: %zu entries as addresses, %zu found again, %zu lines asked for, %d looks that differ from those of a ring of lines\n", entries, found, asked, differ);
    if (differ || plain || asked < 1000000 || found < 1000 || other < 1000000) ++failures;
  }
  {  // 18
    std::mt19937 rng(1847);
    int differ = 0, wrong = 0, late = 0;
    size_t entries = 0, asked = 0, turned = 0, held = 0;
    // (a) AskBatches names AskLines' lines in its order, stops where it stops and leaves the same table, whatever the budgets are
    for (int game = 0; game < 60; ++game) {
      const uint32_t first = game % 3 ? kSize + rng() % kSize : 0u - rng() % 60000, step = game % 6 ? 1 + rng() % 100 : 16;
      std::vector<uint32_t> ring(kSize), round(200 + rng() % 12000), la, lb;
      auto a = std::make_unique<Follower>(), b = std::make_unique<Follower>(), c = std::make_unique<Follower>(), d = std::make_unique<Follower>();
      for (Follower* f : {a.get(), b.get(), c.get(), d.get()}) f->Start(ring.data(), first);
      a->ahead = b->ahead = c->ahead = 16 + rng() % 4000;
      b->step = c->step = step;
      const uint32_t kinds = game % 2 ? 0x3FFFFFF : 300 + rng() % 30000;
      const auto Entry = [&] {
        const uint32_t line = 1 + rng() % kinds;
        return rng() % 500 == 0 ? line | (rng() % 10) << 26 : line;
      };
      for (uint32_t& e : round) e = Entry();
      const uint32_t change = 5 + rng() % 200, most = 1 + rng() % 1500, asks = 1 + rng() % 300, every = 1 + rng() % 300;
      uint32_t w = first;
      for (int r = 0; r < 12; ++r)
        for (size_t k = 0; k < round.size(); ++k) {
          if (rng() % change == 0) {
            if (rng() % 4 == 0) k = rng() % round.size();
            else if (rng() % 2) k = std::min(round.size() - 1, k + rng() % 20);
            else round[k] = Entry();
          }
          ring[w++ & kMask] = round[k];
          if (rng() % every) continue;
          if (rng() % 3000 == 0) for (uint32_t n = rng() % (3 * kSize); n; --n) ring[w++ & kMask] = round[n % round.size()];
          bool left_a = true, left_b, left_c, left_d;
          la.clear(), lb.clear();
          const uint32_t ta = a->Step(w & kMask, most, asks, [&](uint32_t l) { la.push_back(l); }, &left_a);
          const uint32_t tb = b->Step(w & kMask, most, asks, [&](uint32_t l) { lb.push_back(l); }, &left_b);
          asked += la.size();
          if (la != lb || ta != tb || left_a != left_b || a->Asked() != b->Asked() || std::memcmp(&a->counts, &b->counts, sizeof(a->counts))) ++differ;
          // (b) Look follows as Follow does, takes no more than it may, asks for no more than it may
          uint32_t n = 0;
          const uint32_t tc = c->Look(w & kMask, most, asks, [&](uint32_t l) { ++n, wrong += l > kLine; }, &left_c), td = d->Follow(w & kMask, most, &left_d);
          turned += n;
          if (tc != td || n > asks || (left_d && !left_c) || c->counts.entries != d->counts.entries || c->counts.same != d->counts.same ||
              c->counts.found != d->counts.found || c->counts.lost != d->counts.lost)
            ++wrong;
        }
      entries += a->counts.entries;
    }
    // (c) a round that stays the same, no line twice in it: Look asks for the lines Step asks for, in its order, at every look
    {
      std::vector<uint32_t> ring(kSize), round(16000), la, lb;
      for (uint32_t k = 0; k < round.size(); ++k) round[k] = 0x2800000 + k * 7;
      auto a = std::make_unique<Follower>(), b = std::make_unique<Follower>();
      a->Start(ring.data()), b->Start(ring.data()), b->step = 16;
      uint32_t w = 0;
      for (int r = 0; r < 12; ++r)
        for (size_t k = 0; k < round.size(); ++k) {
          ring[w++ & kMask] = round[k];
          if (rng() % 200) continue;
          bool left_a = true, left_b = true;
          la.clear(), lb.clear();
          int calls = 0;
          while (left_a) a->Step(w & kMask, 1024, 256, [&](uint32_t l) { la.push_back(l); }, &left_a), ++calls;
          while (left_b) b->Look(w & kMask, 1024, 256, [&](uint32_t l) { lb.push_back(l); }, &left_b), --calls;
          if (r < 3) continue;
          late += la != lb || calls, held += la.size() > 16;
        }
    }
    // (d) a round whose pieces come in another order each time: the short stays at a place inside one look cost few lines more
    size_t by_step = 0, by_look = 0;
    {
      std::vector<uint32_t> ring(kSize);
      auto a = std::make_unique<Follower>(), b = std::make_unique<Follower>();
      a->Start(ring.data()), b->Start(ring.data()), b->step = 16;
      a->ahead = b->ahead = 500;
      uint32_t w = 0;
      for (int r = 0; r < 12; ++r)
        for (int piece = 0; piece < 600; ++piece) {
          const uint32_t from = rng() % 16000, n = piece % 8 ? 1 + rng() % 12 : 200;
          for (uint32_t k = 0; k < n; ++k) ring[w++ & kMask] = 0x2800000 + from + k;
          if (piece % 16) continue;
          bool left = true;
          while (left) a->Step(w & kMask, 1024, 256, [&](uint32_t) { ++by_step; }, &left);
          for (left = true; left;) b->Look(w & kMask, 1024, 256, [&](uint32_t) { ++by_look; }, &left);
        }
    }
    std::printf("  18: %zu entries, %zu lines asked for in batches, %d looks that differ; in turns %zu lines, %d wrong; a steady round: %d looks that differ, %zu of more than sixteen lines; an unsteady one: %zu lines, %zu in turns\n",
                entries, asked, differ, turned, wrong, late, held, by_step, by_look);
    if (differ || wrong || late || asked < 300000 || turned < 300000 || held < 500 || by_step < 20000 || by_look > by_step + by_step * 9 / 20) ++failures;
  }
  {  // 19: port 1850, loads on trial (class 63; in a ring of addresses the last byte of the line): asked for as any line, and passed over in the A/B's off half, by all three ways of asking
    int differ = 0, looks = 0;
    size_t asked = 0, passed = 0;
    std::vector<uint32_t> round(16000);
    std::mt19937 rng(1850);
    for (uint32_t k = 0; k < round.size(); ++k) round[k] = (0x2800000 + k * 7) | (rng() % 3 ? 0 : rng() % 4 ? 63u : 1 + rng() % 62) << 26;
    static const Fan none[4]{};
    for (int way = 0; way < 10; ++way) {  // AskLines, AskBatches, AskFans (with a fan of no lines), and the first two with addresses; on, off
      const bool on = way & 1, addresses = way / 2 > 2;
      std::vector<uint32_t> ring(kSize), like(kSize), la, lb;
      auto a = std::make_unique<Follower>(), b = std::make_unique<Follower>();
      a->Start(ring.data()), b->Start(like.data());
      a->trial = on, b->trial = false;
      if (addresses) a->addresses = true;
      if (way / 2 == 1 || way / 2 == 4) a->step = b->step = 16;
      if (way / 2 == 2) a->fans = b->fans = none, a->rows = b->rows = 4;
      uint32_t w = 0;
      for (int r = 0; r < 8; ++r)
        for (const uint32_t e : round) {
          // the same ring with those entries as plain lines (on), or as what nobody asks for (off)
          ring[w & kMask] = !addresses ? e : e << 6 | (e >> 26 == 63 ? 63 : e >> 26 ? 62u : rng() % 63), like[w++ & kMask] = e >> 26 != 63 ? addresses ? e & kLine : e : on ? e & kLine : 62u << 26 | (e & kLine);
          if (rng() % 100) continue;
          la.clear(), lb.clear();
          for (bool left = true; left;) a->Step(w & kMask, 1024, 256, [&](uint32_t l) { la.push_back(l); }, &left);
          for (bool left = true; left;) b->Step(w & kMask, 1024, 256, [&](uint32_t l) { lb.push_back(l); }, &left);
          if (r < 4) continue;
          ++looks, differ += la != lb;
          for (const uint32_t l : la) (round[(l - 0x2800000) / 7] >> 26 == 63 ? passed : asked) += on ? 1 : 1000000;
        }
    }
    const size_t off_plain = asked / 1000000, off_trial = passed / 1000000, on_plain = asked % 1000000, on_trial = passed % 1000000;
    std::printf("  19: %d looks, %d differ; on: %zu lines and %zu of loads on trial; off: %zu and %zu\n", looks, differ, on_plain, on_trial, off_plain, off_trial);
    if (differ || off_trial || off_plain < on_plain || off_plain > on_plain * 102 / 100 || on_plain < 100000 || on_trial < 30000) ++failures;
  }
  {  // 20: port 1851, how far ahead by the core's clock
    using rex::trail::AheadAt;
    bool ok = AheadAt(1500, 1020) == 1500 && AheadAt(1500, 1963) == 2887 && AheadAt(1500, 1785) == 2625;
    ok &= AheadAt(1500, 0) == 1500 && AheadAt(1500, 600) == 1500 && AheadAt(1500, 5000) == 3000;  // (the clock not known, a slow core, nonsense)
    ok &= AheadAt(3000, 1963) == 4096 && AheadAt(16, 1020) == 16;
    for (uint32_t mhz = 0; mhz < 4000; ++mhz)
      for (const uint32_t a : {16u, 333u, 1500u, 4096u}) ok &= AheadAt(a, mhz) >= a && AheadAt(a, mhz) <= 4096 && AheadAt(a, mhz) <= AheadAt(a, mhz + 1);
    std::printf("  20: visits ahead by the clock: %s\n", ok ? "right" : "WRONG");
    failures += !ok;
  }
  {  // 20: port 1853, the visits the writer passed before a look had asked for them
    std::vector<uint32_t> ring(kSize);
    bool ok = true;
    uint64_t of[4]{};
    const auto play = [&](Follower& f, uint32_t& w, uint32_t visits, uint32_t every) {
      const uint64_t was = f.counts.late;
      for (uint32_t k = 1; k <= visits; ++k, ++w) {
        ring[w & kMask] = 0x2800000 + w % 12000;
        if (k % every) continue;
        for (bool left = true; left;) f.Step((w + 1) & kMask, 1024, 256, [](uint32_t) {}, &left);
      }
      return f.counts.late - was;
    };
    for (const uint32_t step : {0u, 16u}) {
      auto f = std::make_unique<Follower>();
      f->Start(ring.data()), f->ahead = 1500, f->step = step;
      uint32_t w = 0;
      of[0] = play(*f, w, 12000, 300);  // the first round: nothing to be late for
      play(*f, w, 12000, 300);
      of[1] = play(*f, w, 12000, 1500);          // a look just in time each time: none
      of[2] = play(*f, w, 12000, 3000);          // four looks, each 1,500 past the asks' end
      of[3] = play(*f, w, 12000, 1600);          // seven, a hundred each
      ok &= !of[0] && !of[1] && of[2] == 4 * 1500 && of[3] == 7 * 100;
      // a look that asks for nothing (above its limit), then one that does
      const uint64_t was = f->counts.late;
      const uint32_t behind = 12000 - 7 * 1600;  // written, not yet looked at
      for (uint32_t k = 0; k < 2000; ++k, ++w) ring[w & kMask] = 0x2800000 + w % 12000;
      bool left = true;
      while (left) f->Follow(w & kMask, 1024, &left);
      ok &= f->counts.late - was == behind + 2000 - 1500;
      for (uint32_t k = 0; k < 700; ++k, ++w) ring[w & kMask] = 0x2800000 + w % 12000;
      for (left = true; left;) f->Follow(w & kMask, 1024, &left);
      ok &= f->counts.late - was == behind + 2000 - 1500 + 700;
      f->Skip(w & kMask);
    }
    // another order each time: never more than have come
    auto f = std::make_unique<Follower>();
    f->Start(ring.data());
    std::mt19937 rng(1853);
    uint32_t w = 0;
    for (int piece = 0; piece < 4000; ++piece) {
      const uint32_t from = rng() % 16000, n = 1 + rng() % 200;
      const uint64_t was = f->counts.late, had = f->counts.entries;
      for (uint32_t k = 0; k < n; ++k) ring[w++ & kMask] = 0x2800000 + from + k;
      for (bool left = true; left;) f->Step(w & kMask, 1024, 256, [](uint32_t) {}, &left);
      ok &= f->counts.late - was <= f->counts.entries - had;
    }
    std::printf("  20: visits passed before they were asked for: %llu, %llu, %llu, %llu; %s\n", (unsigned long long)of[0], (unsigned long long)of[1], (unsigned long long)of[2],
                (unsigned long long)of[3], ok ? "right" : "WRONG");
    failures += !ok;
  }
  {  // 21: port 1900
    // per cent of a core: following both and asking for both, the first alone, following both without asks (the old way above the limit); nobody followed: 0.5
    const auto play = [&](uint32_t all, uint32_t first, uint32_t follow, bool rest) {
      Limit limit;
      uint64_t now = 100, cpu = 9;
      limit.Begin(now, cpu);
      uint32_t last[10]{}, in = 0, worst = 0, steps[3]{}, before = 0;
      for (int part = 0; part < 5000; ++part) {
        ++steps[limit.step];
        const uint32_t u = limit.step == 0 ? all : limit.step == 1 ? first : rest ? 5 : follow;
        in += u - last[part % 10], last[part % 10] = u, now += 1000, cpu += u;
        if (part >= 20) worst = std::max(worst, in);
        limit.Part(now, cpu, 9, rest);
        if (rest && !limit.step && before && steps[1] < 10) ++failures;  // (back to all of them: not before a second below the limit)
        before = limit.step;
      }
      const double asks = (steps[0] + steps[1]) / 50.0;
      std::printf("  21: %.1f / %.1f / %.1f %% of a core, %s: the first thread asked for in %.0f %% of the time, the others in %.0f %%, the worst second %.1f %%\n", all / 10.0, first / 10.0,
                  follow / 10.0, rest ? "port 1900" : "before", asks, steps[0] / 50.0, worst / 100.0);
      return std::array{asks, worst / 100.0, steps[0] / 50.0};
    };
    if (const auto [had, w0, o0] = play(164, 114, 81, false); true)
      if (const auto [has, w1, o1] = play(164, 114, 81, true); has < 65 || had > 35 || w1 > w0) ++failures;
    if (const auto [has, w, others] = play(108, 87, 61, true); has < 90 || w > 11 || others < 10) ++failures;
    if (const auto [has, w, others] = play(80, 60, 50, true); has < 100 || w > 8 || others < 100) ++failures;
    {  // the one thread it asks for above the limit
      using A = Judge::Asker;
      const auto first = [&](std::initializer_list<A> of) { return Judge::First(of.begin(), int(of.size())); };
      if (first({}) != -1 || first({A{0, 0, true, false}}) != 0) ++failures;
      if (first({A{2, 1, true, false}, A{1, 9, true, false}}) != 0 || first({A{1, 9, true, false}, A{2, 1, true, false}}) != 1) ++failures;  // each has a verdict: what the asks are worth
      if (first({A{2, 1, true, false}, A{1, 9, false, false}}) != 1 || first({A{2, 1, false, false}, A{1, 9, true, false}}) != 1) ++failures;  // one has none: the visits
      if (first({A{9, 100, false, true}, A{9, 130, false, false}}) != 0 || first({A{9, 100, false, true}, A{9, 135, false, false}}) != 1) ++failures;  // beaten by a third
      if (first({A{100, 1, true, true}, A{130, 9, true, false}}) != 0 || first({A{100, 9, true, true}, A{135, 1, true, false}}) != 1) ++failures;
    }
    for (uint32_t k = 0; k < 2000; ++k) {  // the work beside: never right behind a part above the limit, always behind two below it
      Limit limit;
      uint64_t now = 100, cpu = 9;
      limit.Begin(now, cpu);
      std::mt19937 rng(k);
      uint32_t below = 2, kept[rex::runahead::Share::kParts]{}, sum = 0;
      for (int part = 0; part < 60; ++part) {
        const uint32_t u = rng() % 3 ? rng() % 90 : rng() % 400;
        limit.Part(now += 1000, cpu += u, 9, true);
        uint32_t& was = kept[part % rex::runahead::Share::kParts];
        sum += u - was, was = u;
        if (part < int(rex::runahead::Share::kParts)) { below = 0; continue; }  // (the first second is not full yet)
        below = sum * 100 > 9 * 1000 * rex::runahead::Share::kParts ? 0 : below + 1;
        if (below == 0 ? limit.Beside() : below >= 2 && !limit.Beside()) ++failures;
      }
    }
    for (const int kind : {0, 1, 2, 3})  // (2 and 3: with port 1901's memory of what was asked for)
      for (const uint32_t first : {kSize, 0xFFFF0000u}) {
        const bool addresses = kind & 1;
        std::vector<uint32_t> ring(kSize, 0);
        std::mt19937 rng(1900 + addresses);
        const auto word = [&](uint32_t line) { return addresses ? line << 6 | (rng() & 63) : line; };
        std::vector<uint32_t> round(60000);
        for (uint32_t& l : round) l = 0x2800000 + rng() % 4000000;
        auto f = std::make_unique<Follower>();
        f->addresses = addresses, f->once = kind >= 2;
        f->Start(ring.data(), first);
        uint32_t w = first, k = 0;
        const auto write = [&](uint32_t n) { for (; n; --n) ring[w++ & kMask] = word(round[k]), k = k + 1 < round.size() ? k + 1 : 0; };
        const auto look = [&](std::vector<uint32_t>* lines) { return f->Step(w & kMask, 1024, 4096, [&](uint32_t l) { if (lines) lines->push_back(l); }); };
        for (int n = 0; n < 1500; ++n) write(100), look(nullptr);
        uint32_t slowest = 0;
        for (const uint32_t gone : {1u, 99u, 3000u, 59999u, 60000u, 131071u, 131072u, 400001u, 90007u}) {
          write(gone);
          const uint64_t entries = f->counts.entries;
          f->Learn(w & kMask);
          if (f->counts.entries != entries) ++failures;
          std::vector<uint32_t> lines;
          uint32_t until = 0;
          for (uint32_t n = 0; n < 3000 && lines.size() < 50; n += 100) write(100), look(&lines), until = n + 100;
          slowest = std::max(slowest, until);
          if (lines.size() < 50) ++failures;
          for (uint32_t l : lines) {  // each comes in the next 1,600 entries
            bool comes = false;
            for (uint32_t d = 0; d < 1700 && !comes; ++d) comes = round[(k + d) % round.size()] == l;
            failures += !comes;
          }
          for (int n = 0; n < 200; ++n) write(100), look(nullptr);
        }
        std::printf("  21: %s from entry %08X: asking again after %u entries at the latest\n", addresses ? "addresses" : "lines", first, slowest);
        if (slowest > 200) ++failures;
      }
  }
  {  // 22: port 1901
    struct Did {
      std::vector<uint32_t> lines;
      double asks = 0, comes = 0, early = 0;  // a hundred entries; of them, per cent; of the lines the thread comes to anew, per cent
      uint32_t looked = 0;
    };
    // `changes`: of a thousand objects of a round so many go, and as many come: new ones, and three times in four one that stands elsewhere in the round too.
    const auto run = [&](bool once, uint32_t changes, uint32_t look, uint32_t seed) {
      Did did;
      std::mt19937 rng(seed);
      std::vector<uint32_t> ring(kSize, 0), round(24000), all;
      for (uint32_t& l : round) l = 0x2800000 + rng() % 4000000;
      auto f = std::make_unique<Follower>();
      f->once = once;
      f->Start(ring.data());
      uint32_t w = kSize;
      std::vector<std::pair<uint32_t, uint32_t>> asked;  // the entry it was asked at, the line
      for (int turn = 0; turn < 8; ++turn) {
        std::vector<uint32_t> next;
        for (uint32_t l : round) {
          if (rng() % 1000 < changes) continue;
          if (rng() % 1000 < changes) next.push_back(rng() % 4 ? round[rng() % round.size()] : 0x2800000 + rng() % 4000000);
          next.push_back(l);
        }
        round = next;
        for (uint32_t l : round) {
          ring[w++ & kMask] = l, all.push_back(l);
          if (all.size() % look) continue;
          for (bool left = true; left;) f->Step(w & kMask, 1024, 256, [&](uint32_t l) { asked.push_back({uint32_t(all.size()), l}); }, &left);
        }
      }
      const uint32_t from = uint32_t(all.size() / 2);
      std::unordered_map<uint32_t, uint32_t> at, seen;  // the line's last ask, its last visit
      size_t a = 0;
      uint32_t anew = 0, early = 0, comes = 0, asks = 0;
      std::unordered_map<uint32_t, std::vector<uint32_t>> visits;
      for (uint32_t k = 0; k < all.size(); ++k) visits[all[k]].push_back(k);
      for (const auto& [when, l] : asked) {
        did.lines.push_back(l);
        if (when < from || when + 4000 > all.size()) continue;
        ++asks;
        const auto it = visits.find(l);
        if (it == visits.end()) { ++failures; continue; }  // (no such line)
        const auto v = std::lower_bound(it->second.begin(), it->second.end(), when);
        comes += v != it->second.end() && *v < when + 4000;
      }
      for (uint32_t k = 0; k < all.size(); ++k) {
        for (; a < asked.size() && asked[a].first <= k; ++a) at[asked[a].second] = asked[a].first;
        const auto s = seen.find(all[k]);
        if (k >= from && (s == seen.end() || k - s->second > 8000)) {
          const auto q = at.find(all[k]);
          ++anew, early += q != at.end() && k - q->second < 4000;
        }
        seen[all[k]] = k;
      }
      did.asks = 100.0 * asks / (all.size() - from - 4000), did.comes = 100.0 * comes / asks, did.early = 100.0 * early / anew;
      return did;
    };
    for (uint32_t look : {60u, 260u}) {
      const Did a = run(false, 0, look, 1901), b = run(true, 0, look, 1901);
      // (the first round has a few objects by chance that were there before: from the third on there is nothing to jump to)
      if (b.lines.size() < 150000 || a.lines.size() < b.lines.size() || !std::equal(b.lines.end() - 120000, b.lines.end(), a.lines.end() - 120000)) {
        std::printf("  22: %zu and %zu lines asked for in a round that stays the same\n", a.lines.size(), b.lines.size());
        ++failures;
      }
      const Did c = run(false, 50, look, 1902), d = run(true, 50, look, 1902);
      std::printf("  22: a look every %u entries: %.1f asks a hundred entries before, %.1f %% of them come, %.1f %% of the new lines asked for; port 1901: %.1f, %.1f %%, %.1f %%\n", look, c.asks,
                  c.comes, c.early, d.asks, d.comes, d.early);
      // (without the memory of the pieces gone over: 36 and 68 %)
      if (d.asks > c.asks * (look == 60 ? 0.34 : 0.675) || d.comes < c.comes + 10 || d.early < c.early) ++failures;
    }
    {  // a look that finds 900 entries at another place asks there at once; one that finds a few does not, and does once there are thirty-two
      std::mt19937 rng(7);
      std::vector<uint32_t> ring(kSize, 0), round(30000);
      for (uint32_t& l : round) l = 0x2800000 + rng() % 4000000;
      for (const uint32_t there : {900u, 20u, 40u}) {
        auto f = std::make_unique<Follower>();
        f->once = true;
        f->Start(ring.data());
        uint32_t w = kSize, asks = 0;
        const auto write = [&](uint32_t from, uint32_t n) { for (uint32_t k = 0; k < n; ++k) ring[w++ & kMask] = round[(from + k) % round.size()]; };
        const auto look = [&] { asks = 0; for (bool left = true; left;) f->Step(w & kMask, 1024, 256, [&](uint32_t) { ++asks; }, &left); return asks; };
        for (int k = 0; k < 700; ++k) write(k * 100, 100), look();
        write(15008, there);  // (another place: an entry whose place was written down)
        if (const uint32_t got = look(); there == 20 ? got != 0 : got < 500) ++failures, std::printf("  22: %u asks after %u entries at another place\n", got, there);
        if (there == 20) {
          write(15028, 20);
          if (look() < 500) ++failures;
        }
      }
    }
  }
  std::printf("trail_test: %s (%d failures)\n", failures ? "FAIL" : "PASS", failures);
  return failures != 0;
}

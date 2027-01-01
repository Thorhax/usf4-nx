// Port 1538: render/unseen_chain.h. A renderer in small: targets and textures that hand their images on, lists whose commands run only when
// they are sent, and an interval that is written until then. Random frames around a depth of field (one blur or two, and a mix), with
// draws, resolves, clears, uploads and list ends in every place, are drawn twice at once: as the port draws them and whole. Every pixel
// a mix or any other draw writes must be the same, but where the port says itself that a texture drawn in part was read in a later list.
// Port 1549: some blurs read from anywhere (twice their own place), and some mixes take nothing of the blur whatever the depth.
// Port 1730: no such exception any more: what is read in a later list is drawn then, from the picture that was kept, while its texture was
// resolved into again and images went from hand to hand.
//   clang++ -std=c++20 -O2 -I app/src/renut_engine/gpu tools/tests/unseen_chain_test.cpp
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <memory>
#include <random>
#include <utility>
#include <vector>

#include "render/unseen_chain.h"

using namespace renut::gpu;

static std::mt19937 rng(1538);
static int Rnd(int n) { return int(rng() % unsigned(n)); }
static uint64_t Mix(uint64_t a, uint64_t b) { return (a ^ b * 0x9E3779B97F4A7C15ull) * 0xFF51AFD7ED558CCDull ^ (a >> 29); }

constexpr int kWidth = 96, kTile = 8;
struct Pixels {  // as the port has it, and as it would be drawn whole
  uint64_t port[kWidth] = {}, whole[kWidth] = {};
};
struct Image : Pixels {
  bool unseen = false;  // (the port's side of it: known when a command is recorded, not when it runs)
  uint32_t sharers = 0;
};
using ImagePtr = std::shared_ptr<Image>;
static ImagePtr Fresh() {
  auto i = std::make_shared<Image>();
  const uint64_t v = rng();
  for (int p = 0; p < kWidth; ++p)
    i->port[p] = i->whole[p] = Mix(v, uint64_t(p));
  return i;
}
struct Texture;
struct Target {
  ImagePtr image = Fresh();
  std::vector<Texture *> handed;
  uint64_t writes = 0;
};
struct Texture {
  ImagePtr own = Fresh(), held;
  bool held_current = false, gpu_written = true;
  Target *from = nullptr;
  const ImagePtr &now() const { return from ? from->image : held_current ? held : own; }
};
struct Interval {
  float lo = 2, hi = -1;
  bool sent = false;  // with its list: not to be written any more
};
struct Tiles {
  bool needed[kWidth / kTile] = {};
};

static uint64_t drawn_in_part = 0, tiles_out = 0, again = 0, late = 0, checked = 0, nothing = 0, nothing_anywhere = 0;
static uint64_t left_apart = 0, unkept = 0, busy = 0, waited = 0;
static int fails = 0;

struct Kept {
  uint64_t shader = 0;
  int reach = 0, scale = 1;
};
// Every pixel from those around it, or around 'scale' times its place.
static uint64_t BlurPixel(const uint64_t (&in)[kWidth], int p, const Kept &k) {
  uint64_t a = k.shader;
  for (int q = p * k.scale - k.reach; q <= p * k.scale + k.reach; ++q)
    a = ::Mix(a, in[std::clamp(q, 0, kWidth - 1)]);
  return a;
}

struct Renderer {
  UnseenChain chain;
  UnseenLearned learned;
  UnseenKept<Image> kept;
  Kept blurs[UnseenChain::kPasses];
  std::vector<ImagePtr> aside;  // images nobody has, for whoever needs one next
  Target s, other_target, scene;
  Texture x, t, z, u, w;
  std::vector<std::function<void()>> list;
  uint64_t generation = 1, draws = 0, frame = 1;
  std::shared_ptr<Interval> interval;
  std::shared_ptr<Tiles> tiles;
  Target *masked = nullptr;  // whose size the mask has
  uint64_t flagged_list = 0;
  int kept_passes = 0;
  Kept kept_blurs[UnseenChain::kPasses];
  int stale = 0;  // broken on purpose: 1 the focus of the frame before, 2 its depth
  Interval last_range;
  ImagePtr last_depth;

  void Send() {
    for (auto &c : list)
      c();
    list.clear();
    if (interval)
      interval->sent = true;
    ++generation;
    draws = 0;
  }
  void Write(Interval v) {
    if (interval->sent && fails++ < 5)
      std::printf("FAILED: an interval written after its list was sent\n");
    *interval = v;
  }
  void Unhand(Texture &d) {
    if (d.from)
      std::erase(d.from->handed, &d);
    d.from = nullptr;
  }
  static void Copy(const ImagePtr &from, const ImagePtr &to, std::vector<std::function<void()>> &l) {
    l.push_back([from, to] { static_cast<Pixels &>(*to) = *from; });
  }
  void PutAside(ImagePtr image) {
    if (image)
      aside.push_back(std::move(image));
  }
  void LeaveShared(Texture &d) {
    if (!d.held)
      return;
    d.held->unseen = false;  // (nobody asks for it any more)
    if (!d.held->sharers)
      return;
    --d.held->sharers;
    d.held.reset();
  }
  void BeforeRead(Texture &d, bool for_another = false) {  // UnseenBeforeReadLocked
    if (!d.held_current || !d.held->unseen)
      return;
    switch (kept.Reads(*d.held, generation)) {
    case UnseenKept<Image>::Read::kTakeBack:
      Write({});
      ++again;
      break;
    case UnseenKept<Image>::Read::kDraw:
      ++late;
      left_apart += kept.source()->sharers == 0;
      list.push_back([from = kept.source(), to = d.held, passes = kept_passes, one = kept_blurs[0], two = kept_blurs[1]] {
        uint64_t first[kWidth];
        for (int p = 0; p < kWidth; ++p)
          first[p] = BlurPixel(from->port, p, one);
        for (int p = 0; p < kWidth; ++p)
          to->port[p] = passes == 2 ? BlurPixel(first, p, two) : first[p];
      });
      break;
    case UnseenKept<Image>::Read::kLost:
      if (fails++ < 5)
        std::printf("FAILED: nothing is kept to draw it from\n");
    }
    PutAside(kept.Drop());
    if (for_another)
      return;
    learned.Pause(frame);
    learned.pause_until = frame + 2;  // (or nothing more would happen)
  }
  void DrawOut(Texture &d) {  // MaterialiseLocked
    BeforeRead(d);
    const ImagePtr now = d.now();
    d.own = Fresh();
    Copy(now, d.own, list);
    Unhand(d);
    if (d.held_current)
      LeaveShared(d);
    d.held_current = false;
  }
  void Take(Target &target) {  // before a write over all of it
    if (target.handed.empty())
      return;
    Texture *const taker = target.handed.back();
    while (target.handed.size() > 1)
      DrawOut(*target.handed.front());
    Unhand(*taker);
    LeaveShared(*taker);
    if (!taker->held && !aside.empty()) {
      taker->held = std::move(aside.back());
      aside.pop_back();
    }
    if (!taker->held)
      taker->held = Fresh();
    std::swap(taker->held, target.image);
    target.image->unseen = false;  // (its picture is whole)
    if (target.image->sharers && fails++ < 5)
      std::printf("FAILED: a target has an image that others read\n");
    taker->held_current = true;
  }
  void BeforeWrite(Target &target, bool covers) {
    if (covers)
      Take(target);
    while (!target.handed.empty())
      DrawOut(*target.handed.front());
    ++target.writes;
  }
  void Clear(Target &target) {
    BeforeWrite(target, true);
    const uint64_t v = Rnd(3);
    list.push_back([i = target.image, v] {
      for (int p = 0; p < kWidth; ++p)
        i->port[p] = i->whole[p] = v;
    });
  }
  void Fill(Target &target) {
    BeforeWrite(target, true);
    list.push_back([i = target.image, v = rng()] {
      for (int p = 0; p < kWidth; ++p)
        i->port[p] = i->whole[p] = ::Mix(v, uint64_t(p));
    });
  }
  void Upload(Texture &d, const ImagePtr &image) {
    Unhand(d);
    LeaveShared(d);
    d.held_current = false;
    d.own = image;
  }
  void Resolve(Target &from, Texture &to, bool left) {
    chain.Resolve();
    Unhand(to);
    LeaveShared(to);
    to.held_current = false;
    if (left) {
      to.from = &from;
      from.handed.push_back(&to);
      chain.Left(&from, &to, from.writes);
    } else {
      to.own = Fresh();
      Copy(from.image, to.own, list);
    }
  }

  // Every pixel from the texture's around it; with a told reach below 0 around twice its place.
  void Blur(Target &target, Texture &from, uint64_t shader, int reach, int told_reach, bool covers) {
    BeforeWrite(target, covers);
    if (from.from == &target)
      DrawOut(from);
    UnseenBlur b;
    b.target = &target;
    b.reads = &from;
    b.shader = shader;
    b.reach = told_reach;
    if (chain.Blur(b, generation, draws) == 0 && learned.Expects(b, frame) && flagged_list != generation) {
      interval = std::make_shared<Interval>();
      tiles = std::make_shared<Tiles>();
      const int border = learned.border;
      if (border >= UnseenChain::kAnywhere && fails++ < 5)
        std::printf("FAILED: a mask with no border\n");
      list.push_back([depth = stale == 2 && last_depth ? last_depth : z.now(), interval = interval, tiles = tiles, border, none = learned.none] {
        for (int k = 0; k < kWidth / kTile; ++k) {
          float lo = none ? 0 : 2, hi = none ? 1 : -1;  // (one mask for all: no depth is read)
          for (int p = k * kTile - border; p < (k + 1) * kTile + border && !none; ++p) {
            const float d = float(depth->port[(p + kWidth) % kWidth] % 1024) / 1024.0f;
            lo = std::min(lo, d);
            hi = std::max(hi, d);
          }
          tiles->needed[k] = !(lo >= interval->lo && hi <= interval->hi);
          tiles_out += !tiles->needed[k];
        }
      });
      if (learned.none)
        chain.Masked(-1, nullptr);
      else
        chain.Masked(border, z.now().get());
      masked = &target;
    }
    BeforeRead(from);
    const Kept k{shader, reach, told_reach < 0 ? 2 : 1};
    blurs[chain.passes() - 1] = k;
    chain.Drawn(target.writes);
    if (chain.passes() == 2 && (from.from || !from.held_current))  // (its texture was written by the CPU since)
      chain.Drawn(~uint64_t(0));
    std::shared_ptr<Tiles> behind = chain.masked() ? tiles : nullptr;
    if (behind && masked != &target && fails++ < 5)
      std::printf("FAILED: another target's mask\n");
    list.push_back([in = from.now(), out = target.image, behind, k] {
      const Pixels source = *in;
      for (int p = 0; p < kWidth; ++p) {
        if (!behind || behind->needed[p / kTile])
          out->port[p] = BlurPixel(source.port, p, k);
        out->whole[p] = BlurPixel(source.whole, p, k);
      }
    });
    ++draws;
  }

  // The sharp picture alone where the depth is in 'range', and the soft one's three pixels too elsewhere. The colour is checked.
  // 'written': the memory of the depth texture was written by the CPU, and binding it for this draw loads that into the image it has.
  // 'none': the sharp picture alone everywhere, and the rule knows it.
  void DepthMix(Target &target, Texture &sharp, Texture &soft, Texture &depth, Interval range, bool covers, const Image *written = nullptr,
                bool none = false) {
    if (none)
      range = {-1e30f, 1e30f};
    BeforeWrite(target, covers);
    for (Texture *d : {&sharp, &soft, &depth})
      if (d->from == &target)
        DrawOut(*d);
    UnseenMix m;
    m.soft = &soft;
    m.depth = &depth;
    m.depth_image = depth.now().get();
    m.reach = 1;
    m.some = range.lo <= range.hi;
    m.none = none;
    if (none && Rnd(2))
      m.depth = m.depth_image = nullptr, m.reach = -1, m.some = false;  // (nobody need look for them)
    int border = 0;
    bool part = false;
    if (chain.Mix(m, generation, draws, border)) {
      part = (m.some || m.none) && chain.MaskFits(m, border) && soft.held_current && !soft.from && !soft.held->sharers;
      const Texture &from = *static_cast<const Texture *>(chain.pass(0).reads);
      if (part && (!chain.Own() || &from == &soft || from.from || !from.held_current))
        part = false, ++unkept;
      if (part && kept.Live()) {
        part = false, ++busy;
        if (kept.Waited()) {
          ++waited;
          for (Texture *d : {&t, &w})
            if (d->held == kept.soft())
              BeforeRead(*d, true);
          if (kept.holds() && fails++ < 5)
            std::printf("FAILED: a chain waited for that nobody can read\n");
        }
      }
      learned.Note(chain.pass(0), m, border, frame);
    }
    BeforeRead(sharp);
    BeforeRead(soft);
    BeforeRead(depth);
    if (written) {
      depth.gpu_written = false;
      list.push_back([to = depth.now(), now = *written] { *to = now; });
    }
    part &= none || UnseenDepthHolds(depth.gpu_written, depth.now().get(), m.depth_image);  // (UnseenAfterLocked)
    list.push_back([a = sharp.now(), b = soft.now(), z = depth.now(), out = target.image, range] {
      const Pixels s0 = *a, s1 = *b;
      for (int p = 0; p < kWidth; ++p) {
        uint64_t port = s0.port[p], whole = s0.whole[p];
        bool looks = false;
        for (int q = p - 1; q <= p + 1; ++q) {  // (a filter's neighbours, the depth's too)
          const float d = float(z->port[std::clamp(q, 0, kWidth - 1)] % 1024) / 1024.0f;
          looks |= d < range.lo || d > range.hi;
        }
        for (int q = p - 1; q <= p + 1 && looks; ++q) {
          port = ::Mix(port, s1.port[std::clamp(q, 0, kWidth - 1)]);
          whole = ::Mix(whole, s1.whole[std::clamp(q, 0, kWidth - 1)]);
        }
        ++checked;
        if (port != whole && fails++ < 5)
          std::printf("FAILED: a mix's pixel %d is another\n", p);
        out->port[p] = out->whole[p] = whole;
      }
    });
    ++draws;
    if (part) {
      Write(stale == 1 ? last_range : range);
      PutAside(kept.Keep(soft.held, static_cast<const Texture *>(chain.pass(0).reads)->held, generation));
      kept_passes = chain.passes();
      std::copy(std::begin(blurs), std::end(blurs), kept_blurs);
      flagged_list = generation;
      ++drawn_in_part;
      nothing += none;
      nothing_anywhere += none && chain.passes() == 2 && chain.pass(1).reach < 0;
    }
  }
  void OtherDraw(Target &target, Texture &from) {  // reads all of 'from'; its result is checked too
    BeforeWrite(target, Rnd(2));
    if (from.from == &target)
      DrawOut(from);
    BeforeRead(from);
    list.push_back([in = from.now(), out = target.image] {
      const Pixels source = *in;
      for (int p = 0; p < kWidth; ++p) {
        ++checked;
        if (source.port[p] != source.whole[p] && fails++ < 5)
          std::printf("FAILED: another draw's pixel %d is another\n", p);
        out->port[p] = out->whole[p] = ::Mix(source.whole[p], 77);
      }
    });
    ++draws;
  }
};

static ImagePtr Depth() {  // flat over stretches, so that whole tiles lie within the interval
  auto depth = Fresh();
  for (int p = 0, level = Rnd(1024); p < kWidth; ++p) {
    if (!Rnd(20))
      level = Rnd(1024);
    depth->port[p] = depth->whole[p] = uint64_t(level);
  }
  return depth;
}

// The focus moves: every frame has another depth and another focus, and the blur is seen in one tile, in none or everywhere. The mask must be
// what THIS frame's depth and focus say, tile for tile; at a camera cut nothing is alike; at a change of the resolution every image is new
// and the passes read another way around; and the depth's memory may be written between the mask and the mix. Answers: wrong tiles.
static uint64_t Focus(int stale, uint64_t &masked) {
  uint64_t wrong = 0;
  for (int run = 0; run < 200; ++run) {
    Renderer r;
    r.stale = stale;
    int reach = 1 + Rnd(3);
    for (int f = 0; f < 60; ++f, ++r.frame) {
      if (!Rnd(20)) {  // the resolution changes
        for (Texture *d : {&r.x, &r.t, &r.z, &r.u, &r.w}) {
          r.Unhand(*d);
          *d = Texture{};
        }
        r.s.image = Fresh();
        reach = 1 + Rnd(3);
      }
      const int focus = Rnd(900);
      const Interval range{float(focus) / 1024.0f, float(focus + 100) / 1024.0f};
      auto depth = std::make_shared<Image>();
      const int kind = Rnd(8), odd = Rnd(kWidth);  // 0: nothing in focus, 1: all of it, else all but a pixel
      for (int p = 0; p < kWidth; ++p)
        depth->port[p] = depth->whole[p] = uint64_t(kind == 0 || (kind > 1 && p == odd) ? (focus + 300) % 1024 : focus + 1 + Rnd(98));
      r.Fill(r.scene);
      r.Resolve(r.scene, r.x, true);
      r.Clear(r.scene);
      r.Upload(r.z, depth);
      r.z.gpu_written = true;  // (a resolve of the depth target)
      r.Clear(r.s);
      r.Blur(r.s, r.x, 11, 2, 2, true);
      r.Resolve(r.s, r.t, true);
      r.Clear(r.s);
      r.Blur(r.s, r.t, 12, reach, reach, true);
      r.Resolve(r.s, r.t, true);
      r.Clear(r.s);
      Image other = *depth;
      const bool written = !Rnd(10);
      if (written)
        other.port[Rnd(kWidth)] = (focus + 300) % 1024;
      const uint64_t before = drawn_in_part;
      r.DepthMix(r.s, r.x, r.t, r.z, range, true, written ? &other : nullptr);
      const bool part = drawn_in_part != before;
      const bool mask = r.chain.masked();
      const std::shared_ptr<Tiles> tiles = r.tiles;
      const int border = r.learned.border;
      r.Send();
      r.last_range = range;
      r.last_depth = depth;
      if (!mask)
        continue;
      masked += part;
      for (int k = 0; k < kWidth / kTile; ++k) {
        bool needed = !part || kind == 0;
        for (int p = k * kTile - border; p < (k + 1) * kTile + border && kind > 1; ++p)
          needed |= (p + kWidth) % kWidth == odd;
        wrong += tiles->needed[k] != needed;
      }
    }
  }
  return wrong;
}

static const int kImages[2] = {};
static_assert(UnseenDepthHolds(true, kImages, kImages) && !UnseenDepthHolds(true, kImages, kImages + 1) && !UnseenDepthHolds(false, kImages, kImages));

#define CHECK(c) do { if (!(c)) { std::printf("FAILED line %d: %s\n", __LINE__, #c); ++fails; } } while (0)
// Orders that the frames above seldom or never have.
static void Directed() {
  const int s = 0, r = 0, x = 0, t = 0, w = 0, z = 0;  // (their addresses are what is told)
  int border = 0;
  const UnseenBlur first{&s, &x, 1, 2}, second{&s, &t, 2, 3};
  const UnseenMix mix{&t, &z, &z, 1, true};
  const auto one = [&](UnseenChain &c, uint64_t list) {
    CHECK(c.Blur(first, list, 5) == 0);
    c.Resolve();
    c.Left(&s, &t, 0);
  };
  UnseenChain c;
  CHECK(!c.Mix(mix, 1, 6, border) && !c.texture() && !c.masked());
  one(c, 1);
  CHECK(c.texture() == &t && c.Mix(mix, 1, 6, border) && border == 2 && !c.Own());
  CHECK(!c.MaskFits(mix, border));
  UnseenMix m = mix;
  m.soft = &w;
  CHECK(!c.Mix(m, 1, 6, border));
  m = mix;
  m.depth = nullptr;
  CHECK(!c.Mix(m, 1, 6, border));
  m = mix;
  m.reach = -1;
  CHECK(!c.Mix(m, 1, 6, border));
  CHECK(!c.Mix(mix, 2, 6, border) && !c.Mix(mix, 1, 7, border) && !c.Mix(mix, 1, 5, border));
  CHECK(c.Blur(second, 1, 6) == 1 && c.passes() == 2);
  CHECK(!c.Mix(mix, 1, 7, border));  // (not resolved yet)
  c.Resolve();
  c.Left(&s, &t, 0);
  CHECK(c.Mix(mix, 1, 7, border) && border == 5);
  c.Masked(5, &z);
  CHECK(c.MaskFits(mix, 5) && !c.MaskFits(mix, 6));
  CHECK(c.Blur(second, 1, 7) == 0 && !c.masked());  // a third begins anew
  one(c, 2);  // its second blur left in another texture, which the mix reads
  CHECK(c.Blur(second, 2, 6) == 1);
  c.Resolve();
  c.Left(&s, &w, 0);
  m = mix;
  m.soft = &w;
  CHECK(!c.Mix(m, 2, 7, border) && !c.Mix(mix, 2, 7, border));
  CHECK(c.Blur(first, 3, 5) == 0);  // a new chain, into that other texture
  CHECK(!c.texture());
  c.Resolve();
  c.Left(&s, &w, 0);
  CHECK(c.Mix(m, 3, 6, border));
  c.Blur(first, 4, 5);  // the resolve is another target's
  c.Resolve();
  c.Left(&r, &t, 0);
  CHECK(!c.Mix(mix, 4, 6, border));
  c.Blur(first, 5, 5);  // not left in the image
  c.Resolve();
  CHECK(!c.Mix(mix, 5, 6, border));
  c.Blur(first, 5, 5);  // twice
  c.Resolve();
  c.Left(&s, &t, 0);
  c.Resolve();
  c.Left(&s, &t, 0);
  CHECK(!c.Mix(mix, 5, 6, border));
  one(c, 6);
  UnseenBlur b = second;
  b.reads = &x;
  CHECK(c.Blur(b, 6, 6) == 0);
  one(c, 6);
  // Port 1549: a second blur that reads from anywhere is the chain's too, but only a mix that needs nothing takes its mask away.
  b = second;
  b.reach = -1;
  CHECK(c.Blur(b, 6, 6) == 1);
  c.Resolve();
  c.Left(&s, &t, 0);
  CHECK(c.Mix(mix, 6, 7, border) && border >= UnseenChain::kAnywhere);
  c.Masked(8, &z);
  CHECK(!c.MaskFits(mix, border));
  UnseenMix nothing_of_it{&t, nullptr, nullptr, -1, false, true};
  CHECK(c.Mix(nothing_of_it, 6, 7, border) && border == 0 && c.MaskFits(nothing_of_it, border));
  c.Masked(-1, nullptr);
  CHECK(c.MaskFits(nothing_of_it, 0) && !c.MaskFits(mix, 0));
  UnseenMix no_image = mix;
  no_image.depth_image = nullptr;
  CHECK(!c.MaskFits(no_image, 0));
  nothing_of_it.soft = &w;
  CHECK(!c.Mix(nothing_of_it, 6, 7, border));
  nothing_of_it.soft = &t;
  {
    UnseenLearned k;
    for (uint64_t f = 1; f <= 3; ++f)
      k.Note(first, mix, UnseenChain::kAnywhere, f);
    CHECK(!k.Expects(first, 4));
    for (uint64_t f = 4; f <= 6; ++f) {
      CHECK(!k.Expects(first, f));
      k.Note(first, nothing_of_it, 0, f);
    }
    CHECK(k.Expects(first, 7) && k.none && !k.depth);
    k.Note(first, mix, 2, 7);
    CHECK(!k.Expects(first, 8) && !k.none && k.border == 2 && k.depth == &z);
  }

  UnseenLearned l;
  for (uint64_t f = 1; f <= 2; ++f)
    l.Note(first, mix, 2, f);
  CHECK(!l.Expects(first, 3));
  l.Note(first, mix, 2, 3);
  CHECK(l.Expects(first, 4) && !l.Expects(first, 5) && !l.Expects(second, 4));
  l.Pause(4);
  CHECK(!l.Expects(first, 4));
  for (uint64_t f = 4; f < 4 + UnseenChain::kPause; ++f)
    l.Note(first, mix, 1, f);
  CHECK(l.border == 2 && !l.Expects(first, 3 + UnseenChain::kPause) && l.Expects(first, 4 + UnseenChain::kPause));
  m = mix;
  m.some = false;
  l.Note(first, m, 2, 4 + UnseenChain::kPause);
  CHECK(!l.Expects(first, 5 + UnseenChain::kPause));
  UnseenLearned gap;
  gap.Note(first, mix, 2, 1);
  gap.Note(first, mix, 2, 2);
  gap.Note(first, mix, 2, 4);
  CHECK(!gap.Expects(first, 5));  // not three in a row
  gap.Note(first, mix, 2, 5);
  gap.Note(first, mix, 2, 6);
  b = first;
  b.reads = &w;
  CHECK(gap.Expects(first, 7) && !gap.Expects(b, 7));

  // Port 1730: whose pixels the blurred texture has.
  UnseenChain o;
  CHECK(!o.Own());
  for (int cleared = 0; cleared < 4; ++cleared) {  // bit 0: between the first blur and its resolve, 1: the second
    o.Blur(first, 9, 5);
    o.Drawn(10);
    o.Resolve();
    o.Left(&s, &t, 10 + (cleared & 1));
    CHECK(o.Own() == !(cleared & 1));
    o.Blur(second, 9, 6);
    CHECK(!o.Own());
    o.Drawn(20);
    o.Resolve();
    o.Left(&s, &t, 20 + (cleared & 2));
    CHECK(o.Own() == !cleared && o.Mix(mix, 9, 7, border));
  }
}

// Port 1730: what is kept, step by step.
static void KeptSteps() {
  using Kept = UnseenKept<Image>;
  Kept k;
  CHECK(!k.Live() && !k.holds() && !k.Drop());
  ImagePtr soft = Fresh(), source = Fresh();
  CHECK(!k.Keep(soft, source, 7) && k.Live() && k.holds() && soft->unseen && source->sharers == 1 && k.source() == source);
  CHECK(k.Reads(*soft, 7) == Kept::Read::kTakeBack && !soft->unseen && !k.Live());
  soft->unseen = true;
  CHECK(k.Reads(*soft, 8) == Kept::Read::kDraw);
  CHECK(k.Reads(*soft, 0) == Kept::Read::kDraw);  // (no list is open: that one was sent)
  CHECK(k.Reads(*source, 7) == Kept::Read::kLost);
  CHECK(!k.Drop() && source->sharers == 0 && !k.holds());  // its texture still has it
  CHECK(k.Reads(*soft, 7) == Kept::Read::kLost);
  k.Keep(soft, source, 0);
  CHECK(k.Reads(*soft, 0) == Kept::Read::kDraw);
  k.Drop();
  k.Keep(soft, source, 8);
  --source->sharers;  // its texture has left it
  ImagePtr next = Fresh();
  soft->unseen = false;
  CHECK(k.Keep(soft, next, 9) == source && next->sharers == 1 && k.source() == next);
  soft.reset();  // the blurred texture is gone
  CHECK(!k.Live() && k.holds());
  for (int i = 0; i < 2 * Kept::kWaits; ++i)
    CHECK(k.Waited() == (i >= Kept::kWaits));
  next->sharers = 2;
  CHECK(!k.Drop() && next->sharers == 1 && !k.Waited());
}

int main() {
  for (int run = 0; run < 1500; ++run) {
    Renderer r;
    const bool two = Rnd(4) != 0;
    int reach = 1 + Rnd(3);
    int noise = 0;  // one place in so many has an odd operation
    bool none = !Rnd(3), anywhere = !Rnd(3), moved = false;
    Interval range{0.25f, 0.8f};
    const auto odd = [&] {
      if (!noise || Rnd(noise))
        return;
      switch (Rnd(17)) {
      case 14: r.Fill(r.scene); break;
      case 15: r.Resolve(r.scene, r.x, true); break;
      case 16: r.Clear(r.scene); break;
      case 0: r.OtherDraw(r.other_target, r.t); break;
      case 1: r.OtherDraw(r.s, r.x); break;
      case 2: r.Send(); break;
      case 3: r.Resolve(r.s, r.w, Rnd(2)); break;
      case 4: r.Resolve(r.s, r.t, Rnd(2)); break;
      case 5: r.Clear(r.s); break;
      case 6: r.Upload(r.t, Fresh()); break;
      case 7: r.Upload(r.x, Fresh()); break;
      case 8: reach = 1 + Rnd(3); break;
      case 9: r.Upload(r.z, Depth()); break;
      case 13: r.Resolve(r.other_target, r.t, Rnd(2)); break;
      case 10: r.OtherDraw(r.s, r.t); break;
      case 11: r.Blur(r.other_target, r.t, 12, 2, 2, true); break;
      case 12: r.DepthMix(r.other_target, r.x, r.t, r.z, range, true); break;
      }
    };
    for (int f = 0; f < 40; ++f, ++r.frame) {
      noise = Rnd(5) ? 0 : 1 + Rnd(8);
      if (noise && !Rnd(4)) {
        r.Upload(r.x, Fresh());
      } else {  // the scene, whose image the texture takes at the clear after it
        r.Fill(r.scene);
        r.Resolve(r.scene, r.x, true);
        if (!noise || Rnd(4))
          r.Clear(r.scene);
      }
      r.Upload(r.z, Depth());
      if (!Rnd(12))
        range = Rnd(3) ? Interval{float(Rnd(500)) / 1024.0f, float(500 + Rnd(500)) / 1024.0f} : Interval{1.0f, 0.0f};
      none ^= !Rnd(12);
      anywhere ^= !Rnd(16);
      odd();
      r.Clear(r.s);
      odd();
      const bool covers = Rnd(40) != 0;
      moved ^= !Rnd(16);
      Texture &into = moved || !Rnd(12) ? r.w : r.t;
      Texture &soft = noise && !Rnd(4) ? r.w : into;  // (what the second blur is resolved into)
      r.Blur(r.s, r.x, 11, 2, Rnd(4) || !anywhere ? 2 : -1, covers);
      odd();
      r.Resolve(r.s, into, noise == 0 || Rnd(6));
      odd();
      if (!noise || Rnd(4))
        r.Clear(r.s);
      odd();
      if (two) {
        r.Blur(r.s, into, 12, reach, anywhere ? -1 : reach, covers);
        odd();
        r.Resolve(r.s, soft, noise == 0 || Rnd(6));
        odd();
        if (!noise || Rnd(4))
          r.Clear(r.s);
        odd();
      }
      r.DepthMix(r.s, r.x, two ? soft : into, r.z, range, covers, nullptr, none);
      odd();
      r.Resolve(r.s, r.u, true);
      odd();
      r.OtherDraw(r.other_target, r.u);
      if (noise && Rnd(2))
        r.OtherDraw(r.other_target, r.w);
      r.Send();
      if (!Rnd(12))  // the blurred texture after all, now or once the scene stands again
        r.OtherDraw(r.other_target, r.t);
      if (!Rnd(6)) {
        r.Fill(r.scene);
        r.Resolve(r.scene, r.x, true);
        r.Clear(r.scene);
        if (Rnd(2))
          r.OtherDraw(r.other_target, soft);
      }
    }
  }
  Directed();
  KeptSteps();
  uint64_t masked = 0, ignore = 0;
  CHECK(Focus(0, masked) == 0 && masked > 4000);
  for (int stale = 1; stale <= 2; ++stale) {  // the frame before's focus or depth must be seen, in the tiles and in the picture
    const int before = std::exchange(fails, 1000);  // (quiet)
    const uint64_t wrong = Focus(stale, ignore);
    const bool seen = wrong > 1000 && fails > 1000;
    fails = before;
    CHECK(seen);
  }
  std::printf("%llu frames of a moving focus with a mask of their own\n", (unsigned long long)masked);
  std::printf("%llu chains drawn in part, %llu tiles left out, %llu read again in the list, %llu later; %llu pixels checked\n",
              (unsigned long long)drawn_in_part, (unsigned long long)tiles_out, (unsigned long long)again, (unsigned long long)late,
              (unsigned long long)checked);
  std::printf("%llu of the chains nobody took anything of, %llu of them with a second blur that reads from anywhere\n",
              (unsigned long long)nothing, (unsigned long long)nothing_anywhere);
  std::printf("%llu of those read later from a picture its texture had left by then; not drawn in part: %llu whose first picture is in no image "
              "of its own, %llu while another chain was kept (%llu of them drawn then)\n",
              (unsigned long long)left_apart, (unsigned long long)unkept, (unsigned long long)busy, (unsigned long long)waited);
  if (drawn_in_part < 3000 || tiles_out < 5000 || again < 20 || late < 500 || nothing < 2000 || nothing_anywhere < 500 || left_apart < 100 ||
      unkept < 100 || busy < 100 || waited < 5) {
    std::printf("FAILED: too little happened\n");
    ++fails;
  }
  std::printf(fails ? "unseen_chain_test: FAILED\n" : "unseen_chain_test: all passed\n");
  return fails != 0;
}

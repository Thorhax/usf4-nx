// render/drop_stamps.h: caches of records that come, get copies, lose them, go and come again at an address used before; objects that name copies
// by the number of their making. An object that stands has every copy it named; one that does not is mostly one that lost one.
//   clang++ -std=c++20 -O2 -static -I app/src tools/tests/drop_stamps_test.cpp -o t && ./t
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <random>
#include <vector>

#include "renut_engine/gpu/render/drop_stamps.h"

using namespace renut::gpu::drop_stamps;

struct Record {
  unsigned copy = 0;  // 0: none
  char more[88];
};
struct Object {
  Record *record[3];
  unsigned copy[3], number;
};

int main() {
  std::mt19937 rnd(29122026);
  static Drops drops;
  unsigned number = 1, next = 1, stood = 0, needless = 0, lost = 0;
  std::vector<Record *> records;
  std::vector<Object> objects;
  const auto drop = [&](Record &r) {
    if (r.copy)
      r.copy = 0, drops.Note(&r, ++number);
  };
  for (int i = 0; i < 600; ++i)
    records.push_back(new Record);
  for (int step = 0; step < 400000; ++step) {
    Record *&r = records[rnd() % records.size()];
    switch (rnd() % 64) {
      case 0:
        drop(*r);
        if (rnd() & 1) {  // erased; the next one is often made at its address
          delete r;
          r = new Record;
        }
        break;
      case 1:
        drops.Note(r, number);  // (a copy no object names: noted without a new number)
        break;
      default:
        break;
    }
    if (!r->copy)
      r->copy = next++;
    if (objects.size() < 900) {
      Object o{{}, {}, number};
      for (int k = 0; k < 3; ++k) {
        o.record[k] = records[rnd() % records.size()];
        if (!o.record[k]->copy)
          o.record[k]->copy = next++;
        o.copy[k] = o.record[k]->copy;
      }
      objects.push_back(o);
    }
    Object &o = objects[rnd() % objects.size()];
    if (o.number == number)
      continue;
    bool stands = true, has = true;
    for (int k = 0; k < 3; ++k)
      stands &= drops.Stands(o.record[k], o.number);
    for (int k = 0; k < 3; ++k) {
      bool alive = false;
      for (Record *a : records)
        alive |= a == o.record[k];
      has &= alive && o.record[k]->copy == o.copy[k];
    }
    if (stands && !has) {
      std::printf("WRONG: an object stands whose copy went\n");
      return 1;
    }
    if (stands) {
      ++stood, o.number = number;
    } else {
      ++(has ? needless : lost);
      o = objects.back(), objects.pop_back();
    }
  }
  std::printf("%u stood, %u lost a copy, %u asked again needlessly: %s\n", stood, lost, needless, needless * 5 < stood ? "ok" : "FAILED");
  return stood < 10000 || lost < 1000 || needless * 5 >= stood;
}

// Port 1472 (host code round, 2026-12-27): sdk/include/rex/input/device_places.h (which guest player each controller is) against the form it
// had inside InputSystem::RefreshDevices before the port, copied here: random controllers come, go and change their numbers through 400,000
// looks; the ordinals, the order and "changed" are the same at every one.
#include <rex/input/device_places.h>

#include <algorithm>
#include <cstdio>
#include <random>

using namespace rex::input;

// ---- before port 1472 (devices_: the last look's; owners: which driver)
static bool Before(std::vector<DeviceInfo> seen, std::vector<InputDriver*> owners, std::vector<DeviceInfo>& devices_,
                   std::vector<InputDriver*>& device_owners_) {
  // Carry forward ordinals already handed out, so a device keeps its guest user
  // when another pad is unplugged.
  bool changed = seen.size() != devices_.size();
  std::vector<bool> fresh(seen.size(), false);
  for (size_t i = 0; i < seen.size(); i++) {
    auto existing = std::find_if(devices_.begin(), devices_.end(),
                                 [&](const DeviceInfo& d) { return d.id == seen[i].id; });
    if (existing != devices_.end()) {
      seen[i].ordinal = existing->ordinal;
      continue;
    }
    fresh[i] = true;
    changed = true;
  }

  // ilomilo-nx (2026-11-25, the user's console: in ilomilo's multiplayer player 1's controller was "not signed in"
  // and could not join, player 2's controller could start it): a device with a player number of its own (the Switch's,
  // the number its lights show) is that player whenever it connected, not the next free one. By connection order a
  // controller that connected or woke after another one was a later player than its number says, and only player 1
  // (guest user 0) has the profile. Contested (the handheld and No1 are both player 1): the one that holds it keeps it,
  // else the first listed. With nobody on player 1, the lowest-numbered device is player 1 (a lone No2 still plays as
  // the profile). Any other device that holds a number one of these now takes is given the lowest free one below.
  // renut-ultimate (port 290's hardening): only the numbers of the four guest users are placed. Ordinal N feeds guest
  // user N for N < 4 only (device_assignment.h), so a controller the Switch numbers No5-No8 is placed as before (the
  // lowest free ordinal), not at an ordinal no user reads while players 2-4 are free.
  {
    constexpr uint32_t kPlacedPlayers = 4;  // XUSER_MAX_COUNT
    std::vector<bool> placed(seen.size(), false);
    bool any_number = false;
    for (size_t i = 0; i < seen.size(); i++) {
      const uint32_t want = seen[i].player_number;
      if (seen[i].synthetic || want == DeviceInfo::kNoPlayerNumber || want >= kPlacedPlayers) continue;
      any_number = true;
      bool loses = false;
      for (size_t j = 0; j < seen.size() && !loses; j++) {
        if (j == i || seen[j].synthetic || seen[j].player_number != want) continue;
        const bool i_holds = !fresh[i] && seen[i].ordinal == want;
        const bool j_holds = !fresh[j] && seen[j].ordinal == want;
        loses = j_holds || (!i_holds && j < i);
      }
      if (loses) continue;
      seen[i].ordinal = want;
      fresh[i] = false;
      placed[i] = true;
    }
    if (any_number) {
      size_t first = seen.size();
      bool one_taken = false;
      for (size_t i = 0; i < seen.size(); i++) {
        if (!placed[i]) continue;
        one_taken = one_taken || seen[i].ordinal == 0;
        if (first == seen.size() || seen[i].player_number < seen[first].player_number) first = i;
      }
      if (!one_taken && first != seen.size()) seen[first].ordinal = 0;
      for (size_t i = 0; i < seen.size(); i++) {
        if (placed[i] || fresh[i] || seen[i].synthetic) continue;
        for (size_t j = 0; j < seen.size(); j++) {
          if (placed[j] && seen[j].ordinal == seen[i].ordinal) {
            fresh[i] = true;  // given the lowest free ordinal below
            break;
          }
        }
      }
    }
  }

  // Runs after the carry-forward pass so a new device cannot take an ordinal a
  // live one is still holding. Lowest free rather than a growing counter,
  // because a reconnected pad arrives as a new device and would otherwise walk
  // off the end of the guest users.
  for (size_t i = 0; i < seen.size(); i++) {
    if (!fresh[i]) {
      continue;
    }
    // Only physical devices consume an ordinal, so the first pad to connect is
    // guest user 0 however many synthetic devices enumerated ahead of it.
    if (seen[i].synthetic) {
      seen[i].ordinal = kSyntheticOrdinal;
      fresh[i] = false;
      continue;
    }
    auto taken = [&](uint32_t candidate) {
      for (size_t j = 0; j < seen.size(); j++) {
        if (!fresh[j] && !seen[j].synthetic && seen[j].ordinal == candidate) {
          return true;
        }
      }
      return false;
    };
    uint32_t ordinal = 0;
    while (taken(ordinal)) {
      ordinal++;
    }
    seen[i].ordinal = ordinal;
    fresh[i] = false;
  }

  // ilomilo-nx: a device whose player changed (the player numbers above) is a change too; compared at the end, so a
  // device that only passes through another number on the way is not.
  for (const auto& device : seen) {
    auto existing = std::find_if(devices_.begin(), devices_.end(),
                                 [&](const DeviceInfo& d) { return d.id == device.id; });
    if (existing != devices_.end() && existing->ordinal != device.ordinal) changed = true;
  }

  for (const auto& old : devices_) {
    if (std::none_of(seen.begin(), seen.end(),
                     [&](const DeviceInfo& d) { return d.id == old.id; })) {
      
      changed = true;
    }
  }

  std::vector<size_t> order(seen.size());
  for (size_t i = 0; i < order.size(); i++) {
    order[i] = i;
  }
  // Stable: synthetic devices share one ordinal, and their relative order
  // decides which answers GetCapabilities when no pad is attached.
  std::stable_sort(order.begin(), order.end(),
                   [&](size_t a, size_t b) { return seen[a].ordinal < seen[b].ordinal; });

  devices_.clear();
  device_owners_.clear();
  for (size_t i : order) {
    devices_.push_back(seen[i]);
    device_owners_.push_back(owners[i]);
  }
  return changed;
}

// ---- InputSystem::Enumerate's way now
static bool Now(const std::vector<DeviceInfo>& list, const std::vector<InputDriver*>& owners, std::vector<DeviceInfo>& devices_,
                std::vector<InputDriver*>& device_owners_) {
  std::vector<SeenDevice> seen;
  for (size_t i = 0; i < list.size(); ++i) seen.push_back({list[i], owners[i]});
  bool changed = PlaceDevices(seen, devices_);
  for (const auto& old : devices_) {
    bool gone = true;
    for (const SeenDevice& s : seen) gone = gone && s.info.id != old.id;
    if (gone) changed = true;
  }
  devices_.clear();
  device_owners_.clear();
  TakeByOrdinal(seen, [&](SeenDevice& s) {
    devices_.push_back(std::move(s.info));
    device_owners_.push_back(s.owner);
  });
  return changed;
}

int main() {
  std::mt19937 rng(1472);
  auto pick = [&](uint32_t n) { return uint32_t(rng() % n); };
  int bad = 0, changes = 0;
  for (int run = 0; run < 4000 && !bad; ++run) {
    std::vector<DeviceInfo> there, a, b;
    std::vector<InputDriver*> owners, oa, ob;
    uint64_t next_id = 1;
    for (int look = 0; look < 100; ++look) {
      const uint32_t what = pick(6);
      if (what == 0 && there.size() < 9) {
        DeviceInfo info;
        info.id = DeviceId(next_id++);
        info.synthetic = pick(4) == 0;
        if (!info.synthetic && pick(3) != 0) info.player_number = pick(6);
        info.name = "pad " + std::to_string(next_id);
        const size_t at = pick(uint32_t(there.size()) + 1);
        there.insert(there.begin() + at, info);
        owners.insert(owners.begin() + at, reinterpret_cast<InputDriver*>(uintptr_t(0x1000 + pick(3) * 0x1000)));
      } else if (what == 1 && !there.empty()) {
        const size_t at = pick(uint32_t(there.size()));
        there.erase(there.begin() + at);
        owners.erase(owners.begin() + at);
      } else if (what == 2 && !there.empty()) {
        DeviceInfo& info = there[pick(uint32_t(there.size()))];
        if (!info.synthetic) info.player_number = pick(4) == 0 ? DeviceInfo::kNoPlayerNumber : pick(6);
      }
      const bool ca = Before(there, owners, a, oa), cb = Now(there, owners, b, ob);
      bool same = ca == cb && a.size() == b.size() && oa == ob;
      for (size_t i = 0; same && i < a.size(); ++i)
        same = a[i].id == b[i].id && a[i].ordinal == b[i].ordinal && a[i].name == b[i].name && a[i].synthetic == b[i].synthetic &&
               a[i].player_number == b[i].player_number;
      changes += ca;
      if (!same) {
        std::printf("run %d look %d: differs\n", run, look);
        ++bad;
        break;
      }
    }
  }
  std::printf("device_places_test: %s (%d changes seen)\n", bad ? "FAILED" : "ok", changes);
  return bad ? 1 : 0;
}

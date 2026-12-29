// Port 1570: the game menu's rumble strength and its short test buzz: sdk/src/input/input_system.cpp as it is, with rex/input/rumble_test_rule.h,
// on pads made here. Built by rumble_menu_test.py (it writes small stand-ins for the drivers' headers: no SDL, no XInput).
#include "../../sdk/src/input/input_system.cpp"

#include <map>
#include <random>
#include <thread>

using namespace rex;
using namespace rex::input;

// What input_system.cpp takes from other files.
namespace rex::latency {
PerFrame g_per_frame;
int g_reads = 0;
void NoteInputRead() { ++g_reads, g_per_frame.input_frame.store(g_per_frame.swaps.load() + 1); }
void BeforeInputRead() {}
void NoteReadTime() {}  // port 2041
}  // namespace rex::latency
namespace rex::cvar {  // (the registry is not part of this test; the values are read and set directly)
std::optional<size_t> RegisterFlag(FlagEntry) { return std::nullopt; }
void UnregisterFlag(std::string_view) {}
void FlagRegistrar::apply_(std::function<void(FlagEntry&)>) {}
}  // namespace rex::cvar

namespace {
int failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

struct Pad {
  bool there = true;
  uint16_t left = 0, right = 0;  // what the motors have
  int tests = 0, sets = 0;
  uint32_t test_ms = 0;
  X_INPUT_GAMEPAD held{};
};
std::map<uint64_t, Pad> pads;

class PadDriver final : public InputDriver {
 public:
  PadDriver() : InputDriver(nullptr, 0) {}
  X_STATUS Setup() override { return X_STATUS_SUCCESS; }
  void EnumerateDevices(std::vector<DeviceInfo>& out) override {
    for (auto& [id, pad] : pads) {
      if (!pad.there) continue;
      DeviceInfo info;
      info.id = DeviceId(id);
      info.synthetic = false;
      out.push_back(info);
    }
  }
  X_RESULT GetDeviceState(DeviceId id, X_INPUT_STATE* out) override {
    if (!pads[uint64_t(id)].there) return X_ERROR_DEVICE_NOT_CONNECTED;
    *out = {};
    if (!menu) out->gamepad = pads[uint64_t(id)].held;  // (a menu keeps the buttons from the game)
    return X_ERROR_SUCCESS;
  }
  X_RESULT GetDeviceCapabilities(DeviceId, uint32_t, X_INPUT_CAPABILITIES*) override { return X_ERROR_SUCCESS; }
  X_RESULT SetDeviceVibration(DeviceId id, X_INPUT_VIBRATION* v) override {
    Pad& pad = pads[uint64_t(id)];
    if (!pad.there) return X_ERROR_DEVICE_NOT_CONNECTED;
    pad.left = v->left_motor_speed, pad.right = v->right_motor_speed;
    ++pad.sets;
    return X_ERROR_SUCCESS;
  }
  X_RESULT TestDeviceVibration(DeviceId id, X_INPUT_VIBRATION* v, uint32_t ms) override {
    ++pads[uint64_t(id)].tests;
    pads[uint64_t(id)].test_ms = ms;
    return SetDeviceVibration(id, v);
  }
  X_RESULT GetDeviceKeystroke(DeviceId, uint32_t, X_INPUT_KEYSTROKE*) override { return X_ERROR_EMPTY; }
  X_INPUT_GAMEPAD DeviceInput(DeviceId id) override { return pads[uint64_t(id)].held; }
  bool menu = false;
};

struct Game {
  InputSystem input{nullptr};
  PadDriver* driver;
  explicit Game(bool single_player, int count) {
    pads.clear();
    for (int i = 0; i < count; ++i) pads[uint64_t(i + 1)] = {};
    auto made = std::make_unique<PadDriver>();
    driver = made.get();
    input.AddDriver(std::move(made));
    input.SetDeviceAssignment(MakeDeviceAssignment(single_player));
    REXCVAR_GET(input_rumble) = true;
    REXCVAR_GET(input_rumble_intensity) = 100;
    Run(10);
  }
  // The game's frames: it reads user 0's pad every 2 ms or so.
  void Run(int ms) {
    const auto end = std::chrono::steady_clock::now() + std::chrono::milliseconds(ms);
    do {
      X_INPUT_STATE state;
      input.GetState(0, &state);
      std::this_thread::sleep_for(std::chrono::milliseconds(1));
    } while (std::chrono::steady_clock::now() < end);
  }
  X_RESULT Set(uint16_t left, uint16_t right, uint32_t user = 0) {
    X_INPUT_VIBRATION v;
    v.left_motor_speed = left, v.right_motor_speed = right;
    return input.SetState(user, &v);
  }
  void Menu(bool open) { driver->menu = open, input.SetMenuOpen(open); }
  void Strength(int percent) { REXCVAR_GET(input_rumble_intensity) = percent, input.TestRumble(); }  // as the menu's row does
};
bool Motors(int pad, uint32_t left, uint32_t right) { return pads[uint64_t(pad)].left == left && pads[uint64_t(pad)].right == right; }
constexpr uint32_t Heavy(int percent) { return RumbleTest::kHeavy * uint32_t(percent) / 100; }
constexpr uint32_t Light(int percent) { return RumbleTest::kLight * uint32_t(percent) / 100; }

// Port 1694: a user without a controller is told so without the lock (InputSystem::Nobody), and one that comes or goes is seen as before.
void Users() {
  Game game(false, 1);
  X_INPUT_STATE state;
  X_INPUT_KEYSTROKE key;
  X_INPUT_CAPABILITIES caps;
  const auto connected = [&](uint32_t user) { return game.input.GetState(user, &state) == X_ERROR_SUCCESS; };
  const auto seen = [&](uint32_t user, bool there) {  // the devices are looked for every 50 ms
    const auto end = std::chrono::steady_clock::now() + std::chrono::milliseconds(400);
    while (connected(user) != there && std::chrono::steady_clock::now() < end) std::this_thread::sleep_for(std::chrono::milliseconds(1));
    return connected(user) == there;
  };
  Check(connected(0) && !connected(1) && !connected(3) && !connected(4) && !connected(0xFF), "one controller: user 0's");
  Check(game.input.GetKeystroke(2, 0, &key) == X_ERROR_DEVICE_NOT_CONNECTED && game.input.GetKeystroke(0, 0, &key) == X_ERROR_EMPTY, "keys the same");
  Check(game.input.GetCapabilities(1, 0, &caps) == X_ERROR_DEVICE_NOT_CONNECTED && game.input.GetCapabilities(0, 0, &caps) == X_ERROR_SUCCESS,
        "capabilities the same");
  pads[2] = {};
  Check(seen(1, true) && connected(0), "a second one, asked for by its own user alone");
  pads[2].there = false;
  Check(seen(1, false) && connected(0), "and gone again");
  pads[1].there = false;
  Check(seen(0, false), "none at all");
  pads[2].there = true;
  Check(connected(1), "with none at all every read looks: found at once");
  // A frame's reads: the probe is told of the first alone.
  latency::g_per_frame.swaps.store(7), latency::g_reads = 0;
  for (int i = 0; i < 4; ++i) (void)connected(uint32_t(i));
  Check(latency::g_reads == 1, "the first read of a frame");
  latency::g_per_frame.swaps.store(8);
  (void)connected(3);
  Check(latency::g_reads == 2, "and of the next");
}

// Port 1910: a driver that says whether it has something new (InputDriver::LookForDevices) against the same one that never says, whose list is
// placed every time as before the port: controllers of two drivers come, go, change their numbers and their names through 200,000 looks; the devices, their
// owners, each user's own and what the drivers are told are the same after every one.
class ListDriver final : public InputDriver {
 public:
  ListDriver(const std::vector<DeviceInfo>& now, bool says_same) : InputDriver(nullptr, 0), now_(now), says_same_(says_same) {}
  X_STATUS Setup() override { return X_STATUS_SUCCESS; }
  void EnumerateDevices(std::vector<DeviceInfo>& out) override { out.insert(out.end(), now_.begin(), now_.end()); }
  bool LookForDevices() override {
    if (says_same_ && seen_.size() == now_.size() && std::equal(seen_.begin(), seen_.end(), now_.begin(), Same)) return ++nothing_new, false;
    seen_ = now_;
    return true;
  }
  void OnDevicesAssigned(const std::vector<DeviceInfo>& devices) override { told.push_back(devices); }
  X_RESULT GetDeviceState(DeviceId, X_INPUT_STATE*) override { return X_ERROR_DEVICE_NOT_CONNECTED; }
  X_RESULT GetDeviceCapabilities(DeviceId, uint32_t, X_INPUT_CAPABILITIES*) override { return X_ERROR_DEVICE_NOT_CONNECTED; }
  X_RESULT SetDeviceVibration(DeviceId, X_INPUT_VIBRATION*) override { return X_ERROR_DEVICE_NOT_CONNECTED; }
  X_RESULT GetDeviceKeystroke(DeviceId, uint32_t, X_INPUT_KEYSTROKE*) override { return X_ERROR_EMPTY; }
  static bool Same(const DeviceInfo& a, const DeviceInfo& b) {
    return a.id == b.id && a.ordinal == b.ordinal && a.name == b.name && a.guid == b.guid && a.synthetic == b.synthetic && a.player_number == b.player_number;
  }
  std::vector<std::vector<DeviceInfo>> told;
  int nothing_new = 0;

 private:
  const std::vector<DeviceInfo>& now_;
  std::vector<DeviceInfo> seen_;
  const bool says_same_;
};

void Lists() {
  std::mt19937 random(1910);
  const auto any = [&](uint32_t n) { return uint32_t(random() % n); };
  std::vector<DeviceInfo> now[2];
  struct Side {
    InputSystem input{nullptr};
    ListDriver* drivers[2];
  };
  uint64_t next = 1;
  int kept = 0, differ = 0;
  for (int run = 0; run < 400; ++run) {
    now[0].clear(), now[1].clear();
    Side sides[2];
    for (int s = 0; s < 2; ++s) {
      for (int d = 0; d < 2; ++d) {
        auto made = std::make_unique<ListDriver>(now[d], s == 1);
        sides[s].drivers[d] = made.get();
        sides[s].input.AddDriver(std::move(made));
      }
      sides[s].input.SetDeviceAssignment(MakeDeviceAssignment(run % 5 == 4));
    }
    for (int look = 0; look < 500; ++look) {
      if (any(3) == 0) {
        std::vector<DeviceInfo>& list = now[any(2)];
        const uint32_t what = any(6);
        if (list.empty() || (what < 2 && list.size() < 5)) {
          DeviceInfo info;
          info.id = DeviceId(next++);
          info.name = "pad " + std::to_string(any(3));
          info.synthetic = any(5) == 0;
          info.player_number = any(2) ? any(6) : DeviceInfo::kNoPlayerNumber;
          list.insert(list.begin() + any(uint32_t(list.size()) + 1), info);
        } else {
          DeviceInfo& info = list[any(uint32_t(list.size()))];
          if (what < 3) list.erase(list.begin() + (&info - list.data()));
          else if (what == 3) info.player_number = any(2) ? any(6) : DeviceInfo::kNoPlayerNumber;
          else if (what == 4) info.name = "pad " + std::to_string(any(3));
          else std::swap(info, list[any(uint32_t(list.size()))]);
        }
      }
      std::vector<DeviceId> room[2];
      for (Side& side : sides) side.input.Enumerate();
      const InputSystem &a = sides[0].input, &b = sides[1].input;
      bool ok = a.devices_.size() == b.devices_.size() && a.nobody_.load() == b.nobody_.load() &&
                std::equal(a.devices_.begin(), a.devices_.end(), b.devices_.begin(), ListDriver::Same);
      for (size_t i = 0; ok && i < a.devices_.size(); ++i)
        ok = (a.device_owners_[i] == sides[0].drivers[1]) == (b.device_owners_[i] == sides[1].drivers[1]);
      for (uint32_t user = 0; user < kMaxGuestUsers; ++user) {
        const auto x = a.assignment_->DevicesForUser(user, room[0]), y = b.assignment_->DevicesForUser(user, room[1]);
        ok = ok && std::equal(x.begin(), x.end(), y.begin(), y.end());
      }
      for (int d = 0; d < 2; ++d) {
        const auto &x = sides[0].drivers[d]->told, &y = sides[1].drivers[d]->told;
        ok = ok && x.size() == y.size() && (x.empty() || std::equal(x.back().begin(), x.back().end(), y.back().begin(), y.back().end(), ListDriver::Same));
      }
      differ += !ok;
    }
    kept += sides[1].drivers[0]->nothing_new;
  }
  Check(differ == 0, "nothing new: the same devices, players and calls as with every list placed again");
  Check(kept > 100000, "and mostly there is nothing new");
}

void Rules() {
  Check(RumbleStrength(true, -5) == 0 && RumbleStrength(true, 900) == 100 && RumbleStrength(true, 35) == 35, "the strength is held to 0-100");
  Check(RumbleStrength(false, 80) == 0, "Rumble off: no strength");
  Check(ShapedGain(100, 100) == 1.0f && ShapedGain(80, 100) == 0.8f, "shaped, 100 %: its own strength exactly");
  Check(ShapedGain(80, 50) == 0.4f && ShapedGain(100, 0) == 0.0f && ShapedGain(900, -5) == 0.0f, "shaped: the two multiply, held to their ranges");
  RumbleTest t;
  const int64_t s = 1000000000;
  t.Advance(0, 100, 0);
  Check(!t.Due(100) && t.Due(95), "nothing to do until something changes");
  t.Ask(s);
  Check(t.Due(100) && t.Advance(s - 1000, 50, 0).began == 0 && t.On(0) && !t.On(1), "asked just after the clock was read: it begins");
  Check(t.LeftMs(s) == 250 + RumbleTest::kGraceMs && t.LeftMs(s * 100) == RumbleTest::kGraceMs, "what a driver is told");
  Check(t.Advance(s + RumbleTest::kLastsNs, 50, 0).ended == 0 && !t.Running(), "its time is over");
  t.Ask(5 * s);
  Check(t.Advance(9 * s, 50, 0).began == RumbleTest::kNobody, "asked while the game read no controller: too late, no buzz");
  t.Ask(10 * s);
  t.Advance(10 * s, 50, 1);
  Check(t.On(1), "player 2's");
  Check(t.Advance(10 * s + 1000, 50, RumbleTest::kNobody).ended == 1, "the controller is gone: over");
  Check(t.Advance(10 * s + 2000, 50, 0).began == RumbleTest::kNobody, "and it does not go on with another one");
  t.Ask(11 * s);
  Check(t.Advance(11 * s, 0, 0).began == RumbleTest::kNobody, "0 %: no buzz");
  t.Ask(12 * s);
  t.SetMenuOpen(false);
  Check(t.Advance(12 * s, 50, 0).began == RumbleTest::kNobody && !t.Due(50), "the menu closed: no buzz, nothing left to do");
}

void Pads() {
  {
    Game g(true, 1);
    g.Set(40000, 20000);
    Check(Motors(1, 40000, 20000), "100 %: the game's own values");
    const int sets = pads[1].sets;
    g.Run(200);
    Check(pads[1].sets == sets && pads[1].tests == 0, "nothing is sent by itself while nothing changes");
    REXCVAR_GET(input_rumble_intensity) = 50;  // (any way it changes, the menu or not)
    g.Run(80);
    Check(Motors(1, 20000, 10000) && pads[1].tests == 0, "a motor that runs takes the new strength at once");
    REXCVAR_GET(input_rumble) = false;
    g.Run(80);
    Check(Motors(1, 0, 0), "Rumble off: a motor that runs stops");
  }
  {
    Game g(true, 1);
    g.Set(1000, 500);
    g.Menu(true);
    g.Run(60);
    Check(Motors(1, 1000, 500) && pads[1].tests == 0, "the menu open: the game's rumble as before");
    g.Strength(50);
    g.Run(80);
    Check(Motors(1, Heavy(50), Light(50)) && pads[1].tests > 0, "the strength changed: a buzz at the new one");
    Check(pads[1].test_ms > 0 && pads[1].test_ms <= 350, "and the driver knows when it ends");
    Check(g.Set(0, 0) == X_ERROR_SUCCESS && Motors(1, Heavy(50), Light(50)), "the game's values wait");
    g.Set(3000, 600);
    g.Run(300);
    Check(Motors(1, 1500, 300), "over: the game's last value, at the new strength");
    g.Strength(55);
    g.Run(80);
    g.Strength(60);
    g.Run(80);
    Check(Motors(1, Heavy(60), Light(60)), "held down: the buzz follows the strength");
    g.Menu(false);
    g.Run(80);
    Check(Motors(1, 1800, 360), "the menu closed: the game's again");
    g.Menu(true);
    g.Strength(0);
    g.Run(80);
    Check(Motors(1, 0, 0), "0 %: still");
    REXCVAR_GET(input_rumble) = false;
    const int tests = pads[1].tests;
    g.Strength(70);
    g.Run(80);
    Check(Motors(1, 0, 0) && pads[1].tests == tests, "Rumble off: no buzz");
    REXCVAR_GET(input_rumble) = true;
    g.Strength(75);
    g.Run(60);
    Check(Motors(1, Heavy(75), Light(75)), "on again: a buzz");
    REXCVAR_GET(input_rumble) = false;
    g.Set(9000, 9000);
    Check(Motors(1, 0, 0), "Rumble off during a buzz: still with the game's next call");
    g.Run(80);
    Check(Motors(1, 0, 0), "and stays so");
  }
  {
    Game g(true, 2);  // two controllers, one player
    pads[1].held.buttons = 0x1000;
    g.Run(60);
    pads[1].held.buttons = 0;
    g.Set(2000, 1000);
    Check(Motors(1, 2000, 1000) && Motors(2, 0, 0), "the game's rumble on the controller in hand");
    g.Menu(true);
    pads[2].held.buttons = 0x0008;  // the menu is worked with the other one
    g.Run(60);
    pads[2].held.buttons = 0;
    g.Strength(80);
    g.Run(80);
    Check(Motors(1, 0, 0) && Motors(2, Heavy(80), Light(80)), "the buzz is on the controller that changed it, and only there");
    g.Run(300);
    Check(Motors(1, 1600, 800) && Motors(2, 0, 0), "over: the game's rumble is where it was");
    g.Strength(85);
    g.Run(80);
    pads[2].there = false;
    g.Run(80);
    Check(Motors(1, 1700, 850), "that controller goes: over, and the other one does not buzz in its place");
    pads[2].there = true, pads[2].left = pads[2].right = 0;
    g.Run(100);
    Check(Motors(2, 0, 0), "it comes back still");
  }
  {
    Game g(false, 2);  // two players
    g.Set(700, 700, 0);
    g.Set(900, 900, 1);
    g.Menu(true);
    pads[2].held.thumb_lx = 32767;
    g.Run(60);
    pads[2].held.thumb_lx = 0;
    g.Strength(90);
    g.Run(80);
    Check(Motors(1, 630, 630) && Motors(2, Heavy(90), Light(90)), "player 2 changes it: player 2's controller");
    g.Run(300);
    Check(Motors(1, 630, 630) && Motors(2, 810, 810), "over: each player's own");
  }
  {
    Game g(true, 0);  // no controller at all
    g.Menu(true);
    g.Strength(40);
    Check(g.Set(0, 0) == X_ERROR_DEVICE_NOT_CONNECTED, "no controller: nothing to buzz");
    pads[1] = {};
    g.Run(400);
    Check(Motors(1, 0, 0), "one connected just after buzzes at most for the rest of the time");
  }
}
}  // namespace

int main() {
  Rules();
  Users();
  Lists();
  Pads();
  if (failures == 0) std::printf("rumble_menu_test: ok\n");
  return failures ? 1 : 0;
}

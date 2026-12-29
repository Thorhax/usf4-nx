# The bench for hand-written natives

It judges a native in about a minute, on the PC, without the game: real calls recorded in play go through the game's own code and through
the native, everything a caller can see is compared, and llvm-mca counts the cycles of both on the Switch's Cortex-A57.

**Read section 3 of [the guide](../../docs/hand-and-machine-optimising-guide.md) first.** It has the two rules (80 % of the replaced
function's cycles or less, aim for half; no lazy conversions), how to choose a function, the plan that comes before any code, worked
examples, and what must be exact. This file is about the tool.

## The commands

    python -I tools/native_bench/nb.py judge <ID> --native "L2*365" --copy "L1*365"

runs everything and says PASS, FAIL or NOT JUDGED with the reasons.

- **The passes.** `L2*365` = "loop L2 of the native goes round 365 times a call". `arm` numbers the loops of both. `paths` prints how often the
  original's go round: take the mean. For your loop: the original's passes x its items a pass / your items a pass. The same for the copy's. A
  function without a loop: `--native once --copy once`. The percentage is that of the function itself: callees and helpers that were not
  inlined are not in it.
- **The return value** is compared only if somebody says what it is: `exact=` in the function's line of `hand.txt`, or `--r3`, `--f1`, `--v1`,
  `--void` (nothing). The first line of the output says which. `returns` shows what the callers read.
- **NOT JUDGED** means something is missing: the passes, what it returns, or a second session of recordings.

| Command | What it is for |
|---|---|
| `ppc <ID>` | The original: each PowerPC instruction as a comment with the recompiler's C++ |
| `calls <ID>` | What it calls, and who calls it |
| `returns <ID>` | Which registers its callers read after the call: the result, and any other one a caller relies on |
| `regs <ID>` | The arguments of the recorded calls (r3-r10; `--from captures2` for another session): what sizes are real |
| `peek <ID> <case> <ADDR> [N]` | A recorded call's memory, before and after (`--from` as well) |
| `paths <ID>` | Which blocks of the original no recorded call ran, and how often its loops go round |
| `check <ID> [--stale] [--fuzz N] [--time] [--from captures2] [--keep A-B] [--verbose]` | The comparison alone, on one session |
| `arm <ID>` | The cycles a pass of every loop, native and copy, with the stack operations in it |
| `asm <ID>`, `copyasm <ID>` | The Switch's instructions of the native, of the copy |
| `pack <ID>` | The recorded calls for the replay inside the game (below) |
| `setup` | Gathers what the bench needs from the port's builds |
| `python tools/native_bench/cycles.py <ID>` | The cycles of whole recorded calls, both sides, no passes to guess (below) |

What `check` compares, and what each line means:

- `REAL CALLS`: the recorded calls as they were. All must be equal, none refused.
- `OTHER WORDS BELOW r1` (`--stale`): each of them three times more, with zeros, any bits and ordinary floats in the stack below r1. A
  native that reads a word nobody wrote for this call is caught here. It would work in every recording and fail in play.
- `FUZZED CALLS` (`--fuzz N`): the recorded calls with some words changed. Only words that read as ordinary floats, and never one
  that is an address in the recorded memory: a list with a changed pointer in it is no case of the game's. (Table Tennis' heap lies
  at BExxxxxx, which reads as -0.3. The Switch crashed on such a call that the PC got through by luck.)
- When one differs, a line `changed:` says which words were changed: is it a call the game could make? If the changed word belongs to a table
  the game searches by halves, say `--keep E78B3AA0-E78B3D78` (also to `judge`): the words at those guest addresses stay as recorded.
- A native may refuse a changed call; `check` counts them.
- `--seconds N`: each recorded call gets its share of that time, so a slow function is tried on all of them, with fewer changes. (`judge`: 40.)

Compared, bit for bit: every byte of the pages the call touched, but for the 128 KB below r1; r1, r2, r13 to r31, f14 to f31, v14 to v31 and v64 to
v127; the store cards; the calls into the renderer; and r3, f1 or v1 if it is the result. (The
store cards of the threads' stacks are not asked for: the renderer never reads them, and `Card()` leaves them out.) No other register is compared: see `returns`.

Which NaN is left where two meet may stay open (the PC and the Switch differ there anyway). The line `ONLY NANS: in N of the calls that differ ...`
counts those changed calls, and `judge` does not fail them. A recorded call has to be equal, NaNs too.

## The cycles of a whole call: `cycles.py`

    python tools/native_bench/cycles.py 82148778 captures3 --calls 4 --each

It runs the Switch's own instructions of the copy and of the native on recorded calls, in a small interpreter, and gives llvm-mca what was
executed, in that order. So a call takes the path it really takes, and callees count. (`arm` gives one loop's pass, and you say how often it goes
round.) Two lines come out: the whole call with all it calls, and "itself": without the functions that ran alike on both sides. Good for the count in
the native's comment.

- Every line is in the first cache and every branch is predicted. What the console adds is waiting and wrong branches: a walk over 999 objects
  counted 27 % of the copy's cycles and took 96 % of its time (`82400C20`), because both waited for the same memory. See the profile's samples.
- State that lives from call to call starts at zero: a native that remembers something shows its first call. Look at single calls (`--each`).
- A line `DIFFERS` is a fault of the interpreter as long as `check` and the replay say equal: a new instruction form, most likely. `--words` shows
  where. The counts may be right all the same.
- A native that is no `n_<ID>.h` (the natives library): `--programs COPIES.elf SHIPPED.elf` takes `sub_<ID>` from two whole programs, the first built
  with that native's line out of `hand.txt`.
  Read its line `not run, stand-ins:` (with `--each`): a function named there was skipped. If your native stands in it, both sides ran the copy, and "equal" and
  100 % say nothing. Which functions are followed is one expression in `Cpu.run`.
- Another port: `tools/native_bench/bench.json` says `"pch"`, the generated `renut_pch.h` of the build that is counted (the game's function
  table is read from it; default `app/generated/renut_pch.h`), and `"hooks"`, the file with the renderer's stand-ins (`""`: none, for a game whose hooks nobody wrote down).
- Calls that run through a self-check show it: a native that compares itself in its first 2,000 calls counts ten times too dear. Set its counter past that first.
- It takes ten seconds to start and about seven for 100,000 instructions: `--calls 4` picks four calls spread over the session.

## Writing one here

| What | Where |
|---|---|
| Your native | `app/src/cpu/hot/natives/n_<ID>.h`: `namespace tt::native { inline bool n_<ID>(PPCContext& ctx, uint8_t* base) }` (no `__restrict` on ctx) |
| Helpers of your own | the same file, in a namespace of their own. Shared by several files: `natives/<topic>.h` |
| The vector layer | `natives/tt_simd.h` (read it first). Something missing? Put it into your own file, for both hosts (`__aarch64__` and the PC) |
| Examples | `n_82341EF0.h` (the solver), `n_82155A10.h` (skinning): the clearest two |

An agent that writes one touches no other file: not `app/generated`, not `tt_simd.h`, not the bench, not another native. It builds and
runs nothing but the bench, and does not commit. Each ID builds in `out/bench/<ID>`, so several can work at once.

The usual stumbling blocks:

- Constants in memory are often (1, 1, 1, 0). Where a lane is an item and not a component, splat the word you mean:
  `splat(ldf(at(base, X)))`, never `ld(X)`.
- `vsel vD, vA, vB, vC` takes vB where the mask is set, and `sel(mask, a, b)` is `mask ? a : b`: so `sel(vC, vB, vA)`.
- The recompiler's C++ has the lanes reversed (`Splat<1>`, `dp_ps 0xEF`). In `f4` lane k is the guest's word k.
- Scalar code: `fmadds` and friends compute in double and round to single once; `lfs` widens, `stfs` narrows.
- Calls: write small or hot callees into the native. For the others `REX_EXTERN(sub_X); sub_X(ctx, base)` with their argument
  registers set, and `ctx.r1` at a safe depth below the caller's frame, restored afterwards.
- Calls into the renderer: call them as the original does. In the bench they are stand-ins (`hooks.cpp`) that log their arguments and
  the data behind them, and the logs must match: same calls, same order.

**Refusing a call** (`return false`, before anything is written) hands it to the machine copy. That a case is missing from the
recordings does not show that it is missing from the game. `paths` names the code no recording ran: record more, handle it, or refuse
it and look at the count of refusals after the first run on the console.

**Done** means: `judge` says PASS, each of its LOOK lines has an answer, the replay below shows 0 differences, and the comment at the top
says what the function does in the game's terms, what the native does differently, both cycle counts, and what it refuses. If the
cycles do not come down, say so plainly. The native then does not go in.

## "The replayed original equals the game's own result in 0"

Look at which words differ (`check <ID> --verbose`) before trusting or dropping such a function. For the drawing functions
(8213F210, 82226048, 8225E560, 82159148, 8215A1F0, 820F0C20) they are fields of the Direct3D device and what the renderer's own hooks
write: dirty masks, sampler words, handles. The stand-ins of `hooks.cpp` log the call and write nothing, for the original and the
native alike, so the comparison of the two holds. Not usable: 8246E1C0 and 8246BFC0 (audio; a page behind D7D5F000 is in no recording,
and XAudio's volume calls have no stand-in).

If it says 0 for a function that said more before, distrust the bench first, whatever it says about the native. Recordings hold the registers in
the order of their time (`kOrder` in `tabletennis_capture.h`; the base's port 1424 moved lr, r1, r2 and r3). Read in the wrong order, some
functions still ran, and both sides did the same nonsense: "64 equal".

## The Switch's own code: the replay inside the game

The bench runs the x86 build. What a native has inside `#if defined(__aarch64__)` (inline assembly, fused operations, `card()`) never runs
there, and one author found a real bug of that kind in their own code. So:

    python -I tools/native_bench/nb.py pack <ID>      # out/ttr/sub_<ID>_1.ttr and _2.ttr: recorded and changed calls, up to 1000 a session

and start the game with `tabletennis_replay` naming the folder that holds them (`tabletennis_replay.cpp`). Before the game would start it
runs each call through the Switch's own machine copy and through the native, compares memory and registers bit for bit, times both
(warm, and with the caches full of something else), and writes `result.txt` there, last line "END: ...". On the PC the program then ends; on the
Switch it waits to be closed by hand. In Ryujinx only the comparison means
anything; the times count on the console. Calls that reach the renderer are not covered: `pack` leaves them out.

After every Switch build: `python -I tools/fixed_ctx_check.py app/out/<build>/renut --game-code "tt::native::"` (in Table Tennis' own tree the
option is built in). Its last line must say "0 change x27" and "0 host functions". A file of natives that calls the game needs
`rex/ppc/fixed_ctx.h` after the precompiled header (`tt_native_prelude.h` has it). The PC cannot show the lack of it.

A finished native goes on every list with `python -I tools/native_bench/enlist.py <ID>[=r3] "what it is"` (`tt_native_list.h`, `tt_native_all.h`,
`hand.txt`, `localized.txt`), then `tools/post_codegen.py` over a fresh tree, then the build.

## Setting it up in a port

Written for Table Tennis and used there only: expect to fix a path or two. The files that go into the game are in `game/` beside this file (in
Table Tennis' own tree: `app/src/cpu` and `app/src/cpu/hot`). Their keys carry Table Tennis' name; rename them if you like. Once:

1. **Tools**: clang, llvm-mca and llvm-lib from msys2's clang64 and devkitA64 (paths at the top of `nb.py`), Visual Studio's C++ tools and a
   Windows 10 kit (found by `pc_env`).
2. **The natives' folder**: `app/src/cpu/hot/natives/` with `tt_simd.h` and `tt_native_prelude.h` from `natives/tabletennis/fast/`. Nothing compiles
   without them.
3. **A PC build** with its copies behind hooks (`SASRT_HOT_IN_PLACE` OFF, the PC's default). The bench links its compiled game code and takes
   the switches of the file that includes your natives (`natives_cpp`) from its `build.ninja`. Run `nb.py setup` again after every sync and rebuild.
   `PC_FLAGS` in `nb.py` must be your PC build's.
4. **A linked Switch build** in which the functions are machine copies, to compare the cycles with, and a configured Switch build folder
   for the compiler's flags.
5. **The recompiler's raw output**: a copy of `app/generated` from before `tools/post_codegen.py`. `ppc`, `calls`, `returns` and `paths` read it.
6. **`bench.json`** beside `nb.py`, if the folders have other names than `CONFIG` in `nb.py`. It can also name an ssh host that has the Switch
   build folder (and the PC one, if you build there): `{"switch_host": "name", "switch_host_dir": "C:/path/to/the/port"}`.
7. **Recording** (`tabletennis_capture.h`, PC only). In `banjo_hot_guest.cpp`: include it after the hooks' declarations; where a hook gets its first
   state, `if (capture::Wanted(h.name)) state = kCount;`; at the start of `Counted`, under `_WIN32`, `if (capture::Wanted(h.name)) { capture::Call(h, ctx,
   base); return; }`. A function can be recorded only if it has a hook: put it on `localized.txt`. Then play with

       banjo_cpu_enhancements = false                    # all copies off, or calls from inside other copies are not seen
       tabletennis_capture = "sub_82341EF0,sub_82155A10"
       tabletennis_capture_dir = "D:/your-port/out/captures"   # the whole path; further sessions: out/captures2, out/captures3 ...
       tabletennis_capture_calls = 64
       tabletennis_capture_after = 60                    # seconds: past the menus

   It keeps about one call a second of each function (`tabletennis_capture_gap_ms`), with every page the call touched and nothing else: the first
   four calls from each caller (told apart by the return addresses) soon, the others by chance. (It used to take the first call after each pause.
   That is the same one of a frame's calls every time: half the calls of `82149CE8` were never seen.) **Make two sessions at least**, different matches,
   modes and characters. Nobody looks at the second while writing.
   **For one rare case** (a native refuses it, and no recording has it): `tabletennis_capture_if = "r6=82248FB8"` records only calls with that value in
   that register, one after each pause (`"f1=odd"`: only calls whose f1 is no normal single-precision number). Which value to ask for, the game says:
   `tabletennis_native_timing = true` logs the arguments of the first twelve refused calls of each native.
   A scripted run that sticks in a menu: press at uneven intervals. (Two runs with a press
   every 12 s never left Table Tennis' main menu; the next, with uneven ones, was in a match after two minutes.)
   `judge`, `paths` and `pack` take every out/captures* folder there is.
8. **Stand-ins for the renderer**: `hooks.cpp` has those of Table Tennis' addresses. Which ones yours lacks is in `out/bench/<ID>/unresolved.txt`
   after the first `check`; a call of one ends as "the original cannot run here".
9. `python -I tools/native_bench/nb.py setup`. It says what is still missing. Again after new recordings or a new code generation.

To run natives of this form in the game: `tabletennis_natives.cpp`, `tt_native_list.h` and `tt_native_all.h` (from `natives/tabletennis/fast/`, the lists emptied) and
the door `tabletennis_hand_physics.h` (included at the end of `banjo_hand_natives.h`). For the replay also `tabletennis_replay.cpp` and `.h`. Both `.cpp` files go into
the sources of `app/CMakeLists.txt`, the natives' one also into `BANJO_HOT_SOURCES` (the game code's options). The replay needs a call of `ReplayIfAsked` in `renut_app.h` once the memory is there, and the renderer's KickOff and BlockOnFence hooks (`device.cpp`) must do nothing
while `g_replaying` is set.

**The recordings and the packed files hold game memory.** They stay in `out/`, are never committed, uploaded or handed on, and are
not left on a card.

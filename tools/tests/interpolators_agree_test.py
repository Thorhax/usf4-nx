#!/usr/bin/env python3
"""Port 1108: XenosRecomp's interpolators (shader_recompiler.cpp INTERPOLATORS) and the host geometry shaders' vertex
(rectangle_list_gs.hlsl, point_sprite_gs.hlsl) are the same list in the same order, whatever the switches of
renut_interpolators.h say; SPIR-V matches the stages by location, so one that is missing moves every later one.

    python tools/tests/interpolators_agree_test.py
"""
import itertools
import os
import re
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
RECOMP = os.path.join(ROOT, "app", "thirdparty", "reblue-XenosRecomp", "XenosRecomp")
HOST = os.path.join(ROOT, "app", "src", "renut_engine", "gpu", "shaders", "host")
SWITCHES = ("RENUT_INTERPOLATOR_POSITION1", "RENUT_INTERPOLATOR_TANGENT1", "RENUT_INTERPOLATOR_COLOR2_4")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read().replace("\r\n", "\n")


def lines_on(text, defines):
    """The lines a preprocessor keeps: #if NAME, #ifdef NAME, #if defined(NAME), #elif, #else, #endif."""
    keep, taken, out = [], [], []
    for line in text.split("\n"):
        s = line.strip()
        m = re.match(r"#\s*(ifdef|ifndef|if|else|elif|endif)\b\s*(.*)", s)
        if not m:
            if all(keep):
                out.append(line)
            continue
        word, rest = m.groups()
        if word == "endif":
            keep.pop()
            taken.pop()
            continue
        names = re.findall(r"\b_*[A-Za-z][A-Za-z0-9_]+\b", rest.split("//")[0])
        on = word == "else" or all(defines.get(n, 0) for n in names if n != "defined")
        if word in ("else", "elif"):
            keep[-1] = on and not taken[-1]
            taken[-1] = taken[-1] or keep[-1]
        else:
            keep.append(not on if word == "ifndef" else on)
            taken.append(keep[-1])
    return out


def recompiler_list(text, defines):
    body = text[text.index("INTERPOLATORS[] ="):]
    body = body[:body.index("\n};")]
    return [(m.group(1).upper(), int(m.group(2)))
            for l in lines_on(body, defines)
            for m in [re.match(r"\s*\{ DeclUsage::(\w+), (\d+) \}", l)] if m]


def shader_list(text, struct, defines):
    out = None
    for l in lines_on(text, defines):
        if out is None:
            if re.match(r"struct %s\b" % struct, l):
                out = []
            continue
        if l.startswith("};"):
            return out
        m = re.match(r"\s*float4 \w+(?:\[(\d+)\])? : ([A-Z]+)(\d+);", l)
        if m:
            out += [(m.group(2), int(m.group(3)) + i) for i in range(int(m.group(1) or 1))]
    raise SystemExit("no struct %s" % struct)


def main():
    failed = 0

    def check(ok, what):
        nonlocal failed
        if not ok:
            failed += 1
            print("FAILED:", what)

    recomp = read(os.path.join(RECOMP, "shader_recompiler.cpp"))
    for values in itertools.product((0, 1), repeat=len(SWITCHES)):
        defines = dict(zip(SWITCHES, values), RENUT_RECOMP=1)
        want = recompiler_list(recomp, defines)
        check(len(want) == 25 + values[0] + values[1] + 3 * values[2], "%d interpolators with %s" % (len(want), values))
        for name in ("rectangle_list_gs.hlsl", "point_sprite_gs.hlsl"):
            text = read(os.path.join(HOST, name))
            check(shader_list(text, "Vertex", defines) == want, "%s Vertex with %s" % (name, values))
            check(shader_list(text, "OutVertex", dict(defines, RENUT_GS_NO_CLIP=1)) == want,
                  "%s OutVertex with %s" % (name, values))
            # Every field is passed on (Out) and, in rectangle lists, made for the fourth corner (Opposite).
            on = "\n".join(lines_on(text, dict(defines, RENUT_GS_NO_CLIP=1)))
            for field in re.findall(r"float4 (\w+)(?:\[\d+\])? : [A-Z]+\d+;", on):
                check(re.search(r"\bo\.%s = v\.%s;" % (field, field), on), "%s: %s not passed on" % (name, field))
                if name.startswith("rectangle"):
                    check(re.search(r"\bd\.%s(\[\w\])? = a\.%s" % (field, field), on), "%s: %s has no fourth corner" % (name, field))

    header = read(os.path.join(RECOMP, "renut_interpolators.h"))
    for s in SWITCHES:
        check(re.search(r"#ifndef %s\n#define %s 0\n#endif" % (s, s), header), "%s is off by default" % s)
        check("#ifdef " + s not in recomp, "%s is tested with #if (0 is off)" % s)

    if failed:
        print("interpolators_agree_test: %d FAILED" % failed)
        return 1
    print("interpolators_agree_test: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())

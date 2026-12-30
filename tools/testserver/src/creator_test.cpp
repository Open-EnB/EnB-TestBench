// The d3d8shot proxy's Creator path mapping (tools/harness/creator_path.h, D3D8SHOT_CREATOR_DIR): built here because
// this is the C/C++ build the bench has on the host (the proxy itself is VC6's). Exit 0 when every check holds
// (tools/test_testserver.py runs it when it is built).
#ifndef _MSC_VER
#include <cstdio>
#define _snprintf snprintf // the header is the proxy's own source (VC6's C); it handles both ways of cutting off
#endif
#include "../../harness/creator_path.h"

#include <cstdio>
#include <string>

namespace {
int failures = 0;
void check(bool ok, const std::string &what) {
    if (!ok) {
        ++failures;
        std::printf("FAIL: %s\n", what.c_str());
    }
}
const char *kDir = "C:\\run\\creator";
const char *kMachine = "C:\\ProgramData\\Westwood Studios\\Earth and Beyond\\Character and Starship Creator\\";

int map(const std::string &leaf, std::string &out, const char *dir = kDir, std::size_t size = 260) {
    char buf[600];
    const std::string name = kMachine + leaf;
    const int r = Creator_Map(dir, name.c_str(), buf, size);
    out = r == CREATOR_NOT ? name : std::string(buf);
    return r;
}
} // namespace

int main() {
    std::string out;
    check(map("Avatar4.dat", out) == CREATOR_MAPPED && out == "C:\\run\\creator\\Avatar4.dat", "a flat file: " + out);
    char buf[64];
    check(Creator_Map(kDir, "C:\\GAME\\CHARACTER AND STARSHIP CREATOR\\Avatar1.dat", buf, sizeof(buf)) == CREATOR_MAPPED &&
              std::string(buf) == "C:\\run\\creator\\Avatar1.dat",
          "any case of the folder");
    check(Creator_Map(kDir, "..\\data\\client\\ini\\fa_fe12a.ini", buf, sizeof(buf)) == CREATOR_NOT,
          "another file: not a Creator path");
    check(Creator_Map(kDir, nullptr, buf, sizeof(buf)) == CREATOR_NOT, "no name");
    for (const char *bad : {"", ".", "..", "..\\foo", "..\\..\\Windows\\win.ini", "sub\\Avatar4.dat", "a/b",
                            "C:x", "Avatar4.dat:stream", "..//x"}) {
        check(map(bad, out) == CREATOR_REFUSED && out.empty(), std::string("refused, empty: '") + bad + "'");
    }
    check(map("Avatar4.dat", out, "") == CREATOR_REFUSED && out.empty(), "no folder: refused");
    check(map("Avatar4.dat", out, kDir, 10) == CREATOR_REFUSED && out.empty(), "does not fit: refused");
    std::printf(failures ? "%d check(s) failed\n" : "creator_path: all checks hold\n", failures);
    return failures ? 1 : 0;
}

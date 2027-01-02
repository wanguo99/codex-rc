"""Explicit references in FE11 and FE12 repair reports, including test corrections.

These are historical investigation scopes. The references include regression
controls and indirect cases. R07, R27 and R35 describe engineering constraints
without individual F/W IDs, so are not attributed to product interactions.
"""

from collections import defaultdict
import subprocess

from fe11_baseline import require
from fe13_mapping_sources import HISTORY, PRODUCT, excerpt

# Each entry gives the issue, line(s) at HISTORY and the IDs named in that scope.
# A repair commit can be earlier than the document which recorded it (R11).
REPAIRS = {
    "e48f9b492c518df3bbe17954783e8d1fb0c6c567": [
        (1, "9", "W08-033 W08-034 W08-035 W12-217 W12-226 W12-228 W12-229 W12-230 W12-233"),
        (2, "10", "W18-712 W18-652 W12-199"),
        (3, "11", "W15-178 W15-186 W09-121 W09-123 W02-037"),
        (4, "12", "W17-086 W17-125"),
        (5, "13", "W18-660 W18-795"),
        (6, "14", "W20-015 W20-016 W20-017 W20-018 W20-019 W20-020 W12-278"),
        (12, "16", "F22-034 W08-048 W08-116 W08-117 W08-118"),
        (13, "17", "W02-028 F02-020"),
        (14, "18", "W18-567 W18-276 W18-278 W18-555 W18-556 W18-557 W18-565 W18-566"),
        (15, "19", "W08-032 W08-034 W12-228"),
    ],
    "036e306ec1c5e66a02369b16a0c36b1d4820bc00": [
        (11, "15", "W18-561 W18-563 W18-565 W18-567"),
    ],
    "bef2b7d7913379ee7d0a400e61ab2a435845f763": [
        (8, "70", "W24-205 W15-191 W03-078 W03-107 W19-466 W19-467 W19-468 W19-469"),
        (9, "71", "W07-266 W07-267 W15-178 W15-179 W15-191"),
        (10, "72", "W08-029 W08-042"),
        (
            16,
            "88-95",
            "W08-032 W15-005 W15-101 W15-108 W15-109 W15-110 W15-209 W15-211 "
            "W16-012 W16-154 W16-162 W16-180 W16-195 W17-002 F09-085 F21-045 F21-048 F21-049 "
            "F11-023 F11-026 F12-013",
        ),
        (17, "97-100", "F24-137 F24-155"),
        (18, "97-101", "W18-565 W18-566 W18-567"),
    ],
    "34380fa04542ec65e09ce2c3708034159b007399": [
        (19, "156", "W20-029 W12-278"),
        (20, "157", "W18-276 W18-286 W18-584 W18-942 W18-943"),
        (21, "158", "W17-086 W17-122 W17-123 W17-125 W17-160"),
        (22, "159", "W17-086 W17-122 W17-125 W17-156"),
        (23, "160", "F18-113 W19-358 W19-777 W19-778"),
    ],
    "fc3d9bd12ff52dd9867073b24211572cf085f991": [
        (24, "174", "W18-618 W12-243"),
        (25, "175", "W19-604 W08-111 W08-112 W08-113"),
        (
            26,
            "176",
            "W24-736 W24-737 W24-738 W21-006 W21-008 W21-169 W19-010 W19-011 "
            "W19-012 W19-013 W19-014 W19-015 W19-469 W07-169",
        ),
    ],
    "6939a5d4a4bee2fbea91fcff52ce598798ccee0e": [
        (28, "191", "W16-154 W16-160 W16-162 W16-179 W16-191 W16-193 W16-195 W16-196"),
        (29, "192", "W08-011"),
        (30, "193", "W19-038"),
        (31, "194", "W17-089 W17-101 W17-106 W17-107 W17-108 W17-109 W17-159"),
        (32, "195", "F12-007 F23-035 W17-133 W17-138 W17-139 W17-140 W17-141 W17-142 W17-143"),
        (33, "196", "W08-119 W08-120"),
        (34, "197", "W09-060 W08-032 W10-088"),
        (36, "199", "F10-015 W10-073 W10-088 W09-060 W17-120"),
    ],
    "fbf6ce517b4b9c098ea0162d86fbdc83c2490890": [
        (37, "209-213", "W18-407 W18-424 W18-736 W18-742 W18-743 W18-780 W18-783 W18-825 W08-032"),
    ],
    "e6015c029c3c1f2e615755a08203f800f76d9ffd": [
        (
            38,
            "225-230",
            "F09-074 W08-015 W08-019 W08-030 W08-032 W08-067 W08-068 W08-069 "
            "W08-070 W08-119 W09-060 W09-102 W09-239",
        ),
        (
            39,
            "232-238",
            "W08-032 W08-035 W08-101 W08-103 W08-105 W08-106 W08-107 W09-035 W09-039 W09-042 W09-043 W09-044",
        ),
        (
            40,
            "240-244",
            "W08-032 W12-065 W12-096 W12-218 W14-011 W14-012 W14-013 W14-014 W14-015 W14-016 W14-017 W22-040",
        ),
        (
            41,
            "246-250",
            "W12-001 W12-014 W12-040 W12-057 W12-058 W12-059 W12-060 W12-061 W12-062 W12-063 W12-279",
        ),
        (42, "252-256", "W19-349 W19-350"),
        (
            43,
            "258-262",
            "F02-003 F03-037 W02-019 W03-001 W03-002 W03-003 W03-004 W03-005 W03-012 "
            "W03-013 W03-014 W03-015 W03-016 W03-017 W03-018 W03-019 W03-020 W03-021 W03-022 W03-023 "
            "W03-024 W03-025 W03-026 W03-027 W03-028 W03-029 W03-030 W03-031 W03-032 W03-033 W03-034 "
            "W03-035 W03-036 W03-037 W03-038 W03-039 W03-040 W03-041 W03-042 W03-043 W03-044 W03-159 "
            "W03-160 W03-162 W03-163",
        ),
        (
            44,
            "264-269",
            "W08-032 W16-154 W16-162 W16-180 W17-052 W17-120 W17-121 W17-205 W17-206 W17-217 W20-197 W21-008",
        ),
    ],
    "95b2ecf3ae33d33c11776c715d6c2239f1808ef6": [
        (45, "273-277", "W19-035 W19-023 W19-027 W19-028"),
    ],
    "0d716125309aa5292112d7447230da03100a826d": [
        (46, "285-289", "F12-021 F18-112 F18-113 W19-055 W19-356 W19-357 W19-358 W19-777 W19-778"),
    ],
    "f1e608378b22c0e7a3945278ab24fe76912269e6": [(47, "303-307", "W09-039 W09-040")],
    "0f7d36abaeb9396d601aa7a9a6b046bb763d4f23": [(48, "320-324", "W18-288 W18-289 W18-290")],
    "9a6b3eb9054b0a53fbc4e7b03a20eef9bd8d80c4": [
        (49, "328-332", "F17-031 W14-004 W14-008 W18-584 W18-585 W18-586 W18-587 W18-603 W18-604 W18-605"),
    ],
    "a739f6876b80bd2afe03dad3f58fd4d906fbc999": [
        (
            50,
            "337-341",
            "W18-297 W18-276 W18-277 W18-278 W18-279 W18-561 W18-562 W18-563 W18-564 W18-565 W18-566 W18-567",
        ),
    ],
    "18cf4a091b7aa601aad2a08fa34fdb489743e0d1": [
        (51, "18-20", "F09-065 W09-122 W09-123 W09-124 W09-125 W09-251"),
        (52, "22-24", "W08-058 W08-059 W08-064 W08-069 W08-070"),
    ],
    "73d6111a67f21122882c804a68e9cddfd4e3bf5d": [
        (53, "31-33", "W16-007 W16-165"),
        (54, "37-40", "W18-471 W19-628"),
    ],
    "15928c4bab46ca89ad0fef762b54fc2320a14769": [
        (55, "45-47", "W21-008 W21-045 W21-046 W21-047 W21-048 W21-049"),
    ],
    "8090faaf343adcb63612b8081266e6bdc4660cfc": [(56, "57", "W09-130 W09-134")],
    PRODUCT: [
        (57, "67", "W09-122 W09-123 W09-124 W09-125 W09-251"),
        (58, "68", "W16-154 W16-162 W16-180"),
    ],
}


def repair_scopes(available):
    commits = set(subprocess.check_output(["git", "rev-list", HISTORY], text=True).splitlines())
    require(REPAIRS.keys() <= commits, "Missing historical repair commits")
    result = defaultdict(list)
    seen = set()
    for commit, repairs in REPAIRS.items():
        for number, lines, ids in repairs:
            issue = f"R{number:02}"
            file = "frontend-fe11-repairs.md" if number <= 50 else "frontend-fe12.md"
            ref = file + ":" + lines
            require(issue in excerpt(HISTORY, "docs/progress/" + ref)[0], f"Missing repair {issue}")
            require(issue not in seen, f"Duplicate repair {issue}")
            seen.add(issue)
            keys = ids.split()
            require(len(keys) == len(set(keys)) and set(keys) <= available, f"Wrong repair scope {issue}")
            item = dict(issue=issue, commit=commit, report=ref)
            if number in (8, 9, 10, 17, 18, 24, 25, 54, 58):
                item["test"] = True
            for key in keys:
                result[key].append(item)
    return result

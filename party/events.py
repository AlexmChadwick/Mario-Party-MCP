"""Special pass-by spaces identified by board event handlers, independent of tile color.
Indexes refer to spaces in the unmodified US board files. Not all event markers
are reachable by normal walking, e.g. room entrances and warp landing points.
"""

LANDMARKS = {
    1: [
        {"Boo": [129, 10], "Bowser": [130], "Whomp": [116, 126, 133], "Koopa": [121]},
        {"Bowser": [85], "lottery": [81]},
        {"Boo": [73], "Toad or Bowser": [74, 76], "bridge toll": [72, 77]},
        {"Boo": [106], "cannon": [101, 90, 107, 103], "Fly Guy": [89], "Bowser": [94]},
        {"Boo": [105], "door": [99, 100, 101, 102]},
        {"tower": [60]},
        {"Bowser": [71], "shortcut roulette": [73, 75, 77]},
        {"warp": [77, 66, 69, 68, 74, 73, 98, 99, 94, 95, 96, 75]},
    ],
    2: [
        {
            "shop": [167],
            "Boo": [175, 180],
            "train station": [174, 176, 178],
            "hootenanny": [171],
            "gate": [148, 149],
        },
        {"shop": [115], "Boo": [125], "gate": [93, 94]},
        {"shop": [11], "Boo": [19, 2, 7, 8], "Big Boo": [21], "gate": [130, 131]},
        {"shop": [2], "Boo": [9, 5], "gate": [121, 122], "countdown": [120]},
        {"shop": [106], "Boo": [108], "gate": [101, 82]},
        {"shop": [140], "Boo": [149, 133], "gate": [113, 114]},
    ],
    3: [
        {
            "shop": [119, 124],
            "Boo": [146],
            "key gate": [123, 121, 76, 63],
            "snowman": [143],
        },
        {"shop": [115, 105], "Boo": [121], "key gate": [133, 135, 134, 136]},
        {"shop": [110, 113], "Boo": [142], "key gate": [116, 140, 117, 141]},
        {
            "shop": [113, 140],
            "Boo": [141],
            "key gate": [112, 105, 136, 107],
            "Monty hut": [115, 104],
        },
        {"shop": [147, 118], "Boo": [79], "key gate": [115, 135, 116, 136]},
        {"shop": [108, 121], "Boo": [127], "key gate": [131, 150, 137, 130]},
    ],
}


def landmarks(game, index):
    return LANDMARKS[game][index] if index < len(LANDMARKS[game]) else {}

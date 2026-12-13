"""Public map rules for the US N64 Woody Woods board (W04)."""

from typing import NamedTuple


class Sign(NamedTuple):
    chain: int
    junction: int
    switch: int
    right: int
    left: int


SIGNS = (
    Sign(2, 116, 79, 80, 78),
    Sign(6, 139, 12, 11, 13),
    Sign(11, 143, 59, 26, 27),
)
HUTS = (115, 104)
WOODY = (63, 73, 74)
EVIL_WOODY = (31, 33, 34)


class Woods(NamedTuple):
    # A hashable snapshot keeps the movement cache specific to these arrows.
    arrows: tuple
    bypass: bool = False
    has_key: bool | None = None

    def for_player(self, player):
        return Woods(
            self.arrows,
            bool(player.get("reverseMushroom") or player.get("reverse")),
            "Skeleton Key" in player.get("items", ()),
        )

    def public(self):
        signs = []
        for sign, direction in zip(SIGNS, self.arrows):
            signs.append(
                {
                    "at": sign.junction,
                    "direction": direction,
                    "left": sign.left,
                    "right": sign.right,
                    "forwardTo": {"left": sign.left, "right": sign.right}.get(
                        direction
                    ),
                    "flipOnLanding": sign.switch,
                }
            )
        return {
            "signs": signs,
            "rule": "Normal forward travel must follow each sign. Landing on its switch flips only that sign. All flip at the start of each new round and when someone pays 5 coins at either Monty hut. Routes assume unchanged arrows and inventory. Recheck after changes. Reverse travel and Reverse Mushroom can override arrows.",
            "montyHuts": list(HUTS),
            "gateReturnIfLockedOrDeclined": RETURNS,
            "fruitControls": "Wait for both icons and use Left or Right to pick the visible fruit. The coin changes coins and the block rolls again. Sides can vary.",
            "landingChoices": [
                {
                    "spaces": list(WOODY),
                    "tree": "Woody",
                    "fruit": ["gain 5 coins", "roll again"],
                },
                {
                    "spaces": list(EVIL_WOODY),
                    "tree": "Evil Woody",
                    "fruit": ["lose 5 coins", "roll backwards"],
                },
            ],
        }


def read_signs(s):
    # Only the three current public arrow models. W04 reads these same
    # selectors at its three junctions. Never infer direction from turn parity.
    return Woods(
        tuple(
            {0: "right", 1: "left"}.get(s.e.s16(s.layout.system + offset), "unknown")
            for offset in (0x3E, 0x40, 0x42)
        )
    )


def player_pattern(pattern, player):
    return pattern.for_player(player) if isinstance(pattern, Woods) else pattern


# Refusing a gate sends the player back over the branch they entered on.
# At the fork W04 resumes forward movement along the other branch.
RETURNS = {
    112: (112, 92, 114, 15),
    105: (105, 58, 57, 142, 39),
}
RETURN_STEPS = {
    (prev, at): dest
    for path in RETURNS.values()
    for prev, at, dest in zip(path, path[1:], path[2:])
}


def gate_exits(b, pattern, reverse, space, prev, exits, conditional=True):
    """Return the available edges and a search key for the return leg."""
    if reverse or not isinstance(pattern, Woods):
        return exits, None
    back = RETURN_STEPS.get((prev, space))
    if back is not None:
        return [(node_for(b, back), False)], prev
    if space in RETURNS:
        bounce = (node_for(b, RETURNS[space][1]), False)
        if pattern.has_key is False:
            return [bounce], None
        if conditional:
            return [(target, True) for target, _ in exits] + [(bounce[0], True)], None
        return [], None
    return exits, None


def node_for(b, space):
    return next((i, c.index(space)) for i, c in enumerate(b["chains"]) if space in c)

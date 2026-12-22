"""Whether a pattern of a barcode validator always gives its answer in time.

The regular expressions of Python try every way to take a text apart before they
say "no", and nothing stops them: a pattern such as ``(a+)+b`` needs years for a
code of forty characters, and the code comes from whoever stands at the reader.
So a pattern is read here before it is saved, and the ways it can take one code
apart are counted; with more than :data:`MAX_WAYS` of them it is refused.

What makes more than one way is a repeated part that is followed by characters it
could take itself: ``[0-9]+-`` ends at the dash and nowhere else, ``.+-`` may end at
any dash. Such a part has as many ways as lengths, parts after each other multiply,
and a repeated part inside another one is out of all limits. The count is an upper
one: a pattern that is let through is quick, a few that would be quick are refused
and have to say more exactly which characters they mean.

Some patterns are not counted at all and are refused for that: looking ahead or
behind from inside a repeated part walks over the rest of the code once more at every
step, a group with settings of its own means other characters than it says, and what
a condition takes depends on what came before.

Only the standard library is used: ``regex`` with its timeout is not among the
requirements of Odoo.
"""

import re

try:
    from re import _compiler as sre_compile
    from re import _parser as sre_parse
except ImportError:  # Python 3.10
    import sre_compile  # pylint: disable=deprecated-module
    import sre_parse  # pylint: disable=deprecated-module

# A longer code is not compared with a pattern at all: it matches none.
PATTERN_CODE_MAX_CHARS = 1024
PATTERN_MAX_CHARS = 500
# Every way costs at most a walk over the code, and one more for each time the
# pattern looks ahead or behind, so this is about 5 million steps.
MAX_WAYS = 5000

# The signs up to here are looked at one by one; of the million above them, only
# as many as a pattern can tell apart.
_FIRST_PLANE = "".join(map(chr, range(0x10000)))
_LAST_SIGN = 0x10FFFF
_REPEATS = ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT")
_LOOK_AROUND = ("ASSERT", "ASSERT_NOT")
_ONE_CHARACTER = ("LITERAL", "NOT_LITERAL", "IN", "ANY", "CATEGORY", "RANGE")


class PatternTooSlow(Exception):
    """The pattern can take one code apart in too many ways."""


class PatternNotCounted(PatternTooSlow):
    """How many ways the pattern has cannot be told."""


def check_pattern(pattern):
    """Raise :class:`PatternTooSlow` for a pattern that may not finish.

    ``re.error``, ``OverflowError`` and ``RecursionError`` of a pattern that cannot
    be read at all are left to the caller."""
    re.compile(pattern)
    if len(pattern) > PATTERN_MAX_CHARS:
        raise PatternTooSlow
    parsed = sre_parse.parse(pattern)
    ways = _PatternWays(parsed).of_sequence(parsed, 0)
    if ways * (1 + _looks_around(parsed)) > MAX_WAYS:
        raise PatternTooSlow


def _looks_around(parsed):
    """How many times a parsed pattern looks ahead or behind, at any depth."""
    if not isinstance(parsed, (list, tuple, sre_parse.SubPattern)):
        return 0
    parts = list(parsed)
    found = len(parts) == 2 and str(parts[0]) in _LOOK_AROUND
    return found + sum(map(_looks_around, parts))


def _signs_named_in(parsed):
    """The numbers of the signs written in a parsed pattern, the two ends of a
    range among them."""
    if isinstance(parsed, sre_parse.SubPattern):
        parsed = list(parsed)
    if not isinstance(parsed, (list, tuple)):
        return
    if len(parsed) == 2:
        name, value = str(parsed[0]), parsed[1]
        if name in ("LITERAL", "NOT_LITERAL"):
            yield value
            return
        if name == "RANGE":
            yield from value
            return
    for part in parsed:
        yield from _signs_named_in(part)


def _signs_above_the_first_plane(parsed):
    """One sign for each group of signs above the first plane that the pattern
    cannot tell apart: a group begins and ends where a sign of the pattern stands (or
    the same letter in the other case), and has at most a digit, a letter and a sign
    that is neither (``\\d`` and ``\\w`` are all that tells signs by their kind)."""
    starts = {len(_FIRST_PLANE)}
    for number in set(_signs_named_in(parsed)):
        sign = chr(number)
        for same in {sign, sign.lower(), sign.upper()}:
            if len(same) == 1 and ord(same) > len(_FIRST_PLANE):
                starts.update((ord(same), ord(same) + 1))
            elif len(same) == 1 and ord(same) == len(_FIRST_PLANE):
                starts.add(ord(same) + 1)
    starts = sorted(start for start in starts if start <= _LAST_SIGN)
    signs = []
    for start, end in zip(starts, starts[1:] + [_LAST_SIGN + 1], strict=False):
        kinds = {}
        for sign in map(chr, range(start, end)):
            kinds.setdefault((sign.isalnum(), sign.isdecimal()), sign)
            if len(kinds) == 3:
                break
        signs.extend(kinds.values())
    return "".join(signs)


class _PatternWays:
    """Counts the ways of one parsed pattern. A set of characters is a number,
    one bit for each sign of the alphabet; the end of the code is the empty set."""

    def __init__(self, parsed):
        self.flags = parsed.state.flags
        self.alphabet = _FIRST_PLANE + _signs_above_the_first_plane(parsed)
        self.everything = (1 << len(self.alphabet)) - 1
        self.known = {}
        # How many repeated parts are around the one that is counted.
        self.repeated = 0

    # -- which characters ---------------------------------------------------
    def _characters(self, item):
        key = repr(item)
        if key not in self.known:
            state = sre_parse.State()
            one = sre_compile.compile(sre_parse.SubPattern(state, [item]), self.flags)
            bits = bytearray(len(self.alphabet) // 8 + 1)
            for match in one.finditer(self.alphabet):
                bits[match.start() >> 3] |= 1 << (match.start() & 7)
            self.known[key] = int.from_bytes(bits, "little")
        return self.known[key]

    @staticmethod
    def _items_of_group(value):
        _group, added, removed, items = value
        if added or removed:
            raise PatternNotCounted
        return items

    def _first_of_item(self, item):
        """``(characters it can begin with, whether it can be empty)``"""
        name, value = str(item[0]), item[1]
        if name in _ONE_CHARACTER:
            return self._characters(item), False
        if name == "AT" or name in _LOOK_AROUND:
            return 0, True
        if name in _REPEATS:
            first, empty = self._first(value[2])
            return first, empty or not value[0]
        if name == "SUBPATTERN":
            return self._first(self._items_of_group(value))
        if name == "ATOMIC_GROUP":
            return self._first(value)
        if name == "BRANCH":
            found = [self._first(branch) for branch in value[1]]
            first = 0
            for characters, _empty in found:
                first |= characters
            return first, any(empty for _characters, empty in found)
        # The text of an earlier group: anything.
        return self.everything, True

    def _first(self, items):
        first = 0
        for item in items:
            characters, empty = self._first_of_item(item)
            first |= characters
            if not empty:
                return first, False
        return first, True

    # -- how many ways ------------------------------------------------------
    @staticmethod
    def _within_the_limit(ways):
        if ways > MAX_WAYS:
            raise PatternTooSlow
        return ways

    def of_sequence(self, items, follow):
        """The ways of ``items`` one after another, with ``follow`` the characters
        that can come after them."""
        ways = 1
        for item in reversed(list(items)):
            ways = self._within_the_limit(ways * self._of_item(item, follow))
            first, empty = self._first_of_item(item)
            follow = first | follow if empty else first
        return ways

    def _of_item(self, item, follow):
        name, value = str(item[0]), item[1]
        if name in _ONE_CHARACTER or name in ("AT", "GROUPREF"):
            return 1
        if name in _REPEATS:
            return self._of_repeat(*value, follow)
        if name == "SUBPATTERN":
            return self.of_sequence(self._items_of_group(value), follow)
        if name == "ATOMIC_GROUP":
            return self.of_sequence(value, follow)
        if name in _LOOK_AROUND and not self.repeated:
            # What follows inside it is the rest of the code, whatever it is.
            return self.of_sequence(value[1], self.everything)
        if name == "BRANCH":
            return self._of_branches(value[1], follow)
        # Looking around from a repeated part, a condition on a group, or something
        # a newer Python brings.
        raise PatternNotCounted

    def _of_branches(self, branches, follow):
        taken = 0
        overlap = False
        each = []
        for branch in branches:
            first, empty = self._first(branch)
            if empty:
                # At the end of the code two empty branches differ in nothing
                # but the time, so the end counts as a sign of its own.
                first |= follow | (1 << len(self.alphabet))
            overlap = overlap or bool(first & taken)
            taken |= first
            each.append(self.of_sequence(branch, follow))
        return self._within_the_limit(sum(each) if overlap else max(each))

    def _of_repeat(self, least, most, items, follow):
        most = min(int(most), PATTERN_CODE_MAX_CHARS)
        least = min(int(least), most)
        first, empty = self._first(items)
        if most <= 1:
            inside = self.of_sequence(items, follow)
            if least == most or not (empty or first & follow):
                return inside
            return self._within_the_limit(1 + inside)
        self.repeated += 1
        inside = self.of_sequence(items, first | follow)
        self.repeated -= 1
        if empty:
            # It may be repeated without taking anything: no end to the ways.
            raise PatternTooSlow
        if inside == 1:
            return most - least + 1 if first & follow else 1
        ways = 0
        for times in range(least, most + 1):
            ways = self._within_the_limit(ways + inside**times)
        return ways

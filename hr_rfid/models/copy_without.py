# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Duplicating a record does not ask for the rights of somebody else's job.

Core reads every copied field with the rights of the person, so one field they
may not see refuses the whole "Duplicate".
"""


def not_seen(records, names):
    """Those of the fields `names` the person may not read."""
    if records.env.su:
        return []
    return [
        name
        for name in names
        if not records.user_has_groups(records._fields[name].groups)
    ]


def copy_data_without(copy_data, default, names):
    """What `copy_data` of core gives, with the fields `names` neither read nor
    copied: the copy takes them as any new record does.

    One that is in `default` stays: the caller has chosen it.
    """
    left_out = dict.fromkeys(set(names) - set(default or ()), False)
    copied = copy_data({**(default or {}), **left_out})
    return copied and [
        {name: value for name, value in vals.items() if name not in left_out}
        for vals in copied
    ]

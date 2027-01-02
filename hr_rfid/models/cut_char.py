# Polimex Holding Ltd. - https://polimex.co
from odoo import fields


class CutChar(fields.Char):
    """A text that is cut to its ``size``, everywhere it is given.

    ``Char(size=...)`` did this until Odoo 19. In 20 the whole value goes to
    the database, which refuses it ("value too long for type character
    varying") - and most of these values are said by a module or a controller:
    a longer version or address would make Odoo refuse the whole report, and
    the module would send the same one for ever.
    """

    def convert_to_cache(self, value, records, validate=True):
        value = super().convert_to_cache(value, records, validate)
        return value[: self.size] if value else value

# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A button that is on a screen does something, and is there when it has to be.

Read from the screens themselves, for every module of the set that is
installed:

- a button that calls a method calls one that exists. "IO Table" in the menu
  of a controller named a window as if it were a method, and only showed an
  error;
- a number that decides whether something is shown is a number. A text "0" is
  not equal to 0 on the screen and "0" > 0 holds there, so a list button with a
  text counter is either never hidden or never shown;
- on a card the number itself is compared, not the text of it: "1,234" is not
  more than 0.
"""

import ast
import re
from pathlib import Path

from odoo.modules.module import get_module_path
from odoo.service.model import get_public_method
from odoo.tests.common import TransactionCase, tagged

NOT_A_NUMBER = ("char", "text", "html", "selection")
CONDITIONS = ("invisible", "column_invisible", "readonly", "required")
SUB_VIEWS = ("list", "form", "kanban", "calendar", "pivot", "graph", "hierarchy")
SCREENS = ("form", "list", "kanban", "hierarchy", "calendar", "search")
TEXT_COMPARED = re.compile(r"record\.(\w+)\.value\s*(?:[<>]=?|[!=]==?)\s*\d")


@tagged("post_install", "-at_install", "rfid", "rfid_screens")
class TestScreensSayWhatTheyMean(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ours = Path(get_module_path("hr_rfid")).parent
        installed = cls.env["ir.module.module"].search([("state", "=", "installed")])
        names = [
            name
            for name in installed.mapped("name")
            if (path := get_module_path(name, display_warning=False))
            and Path(path).parent == ours
        ]
        view_ids = (
            cls.env["ir.model.data"]
            .search([("model", "=", "ir.ui.view"), ("module", "in", names)])
            .mapped("res_id")
        )
        views = cls.env["ir.ui.view"].browse(view_ids).filtered("model")
        cls.screens = [
            (view, view._get_combined_arch())
            for view in cls._roots(views)
            if view.type in SCREENS and view.model in cls.env
        ]

    @classmethod
    def _roots(cls, views):
        roots = views.browse()
        for view in views:
            while view.mode != "primary" and view.inherit_id:
                view = view.inherit_id
            roots |= view
        return roots

    def _nodes(self, node, models):
        """Every node with the models it is about: its own one last, before it
        those of the screens around it."""
        yield node, models
        for child in node.iterchildren(tag="*"):
            inner = models
            if node.tag == "field" and child.tag in SUB_VIEWS:
                field = self.env[models[-1]]._fields.get(node.get("name"))
                if field and field.comodel_name:
                    inner = [*models, field.comodel_name]
            yield from self._nodes(child, inner)

    def _all_nodes(self):
        for view, arch in self.screens:
            for node, models in self._nodes(arch, [view.model]):
                yield view, node, models

    def _compared_with_a_number(self, expression, models):
        """The fields that ``expression`` compares with a number."""
        for part in ast.walk(ast.parse(expression.strip(), mode="eval")):
            if not isinstance(part, ast.Compare):
                continue
            sides = [part.left, *part.comparators]
            if not any(
                isinstance(side, ast.Constant) and type(side.value) in (int, float)
                for side in sides
            ):
                continue
            for side in sides:
                if isinstance(side, ast.Name):
                    model, name = models[-1], side.id
                elif (
                    isinstance(side, ast.Attribute)
                    and isinstance(side.value, ast.Name)
                    and side.value.id == "parent"
                    and len(models) > 1
                ):
                    model, name = models[-2], side.attr
                else:
                    continue
                if name in self.env[model]._fields:
                    yield self.env[model]._fields[name]

    def test_the_screens_of_the_set_are_read(self):
        """Or the tests below would say that nothing is wrong with nothing."""
        self.assertGreater(len(self.screens), 40)

    def test_a_button_calls_a_method_that_is_there(self):
        wrong = []
        count = 0
        for view, node, models in self._all_nodes():
            if node.get("type") != "object" or node.tag not in ("button", "a"):
                continue
            count += 1
            try:
                get_public_method(self.env[models[-1]], node.get("name") or "")
            except Exception as error:
                wrong.append(f"{view.xml_id}: {error}")
        self.assertGreater(count, 60)
        self.assertFalse(wrong, "\n".join(wrong))

    def test_what_is_compared_with_a_number_is_a_number(self):
        wrong = set()
        count = 0
        for view, node, models in self._all_nodes():
            for attribute, value in node.attrib.items():
                if attribute not in CONDITIONS and not attribute.startswith(
                    "decoration-"
                ):
                    continue
                for field in self._compared_with_a_number(value, models):
                    count += 1
                    if field.type in NOT_A_NUMBER:
                        wrong.add(f"{view.xml_id}: {field} in {value!r}")
        self.assertGreater(count, 20)
        self.assertFalse(wrong, "\n".join(sorted(wrong)))

    def test_a_switch_switches_something(self):
        """A switch on a value the system works out goes back by itself."""
        wrong = []
        count = 0
        for view, node, models in self._all_nodes():
            if node.tag != "field" or node.get("widget") != "boolean_toggle":
                continue
            count += 1
            field = self.env[models[-1]]._fields[node.get("name")]
            if field.readonly and not field.inverse:
                wrong.append(f"{view.xml_id}: {field}")
        self.assertGreater(count, 3)
        self.assertFalse(wrong, "\n".join(wrong))

    def test_a_card_compares_the_number_and_not_its_text(self):
        wrong = []
        for view, node, _models in self._all_nodes():
            for attribute, value in node.attrib.items():
                if attribute.startswith("t-") and TEXT_COMPARED.search(value):
                    wrong.append(f"{view.xml_id}: {value}")
        self.assertFalse(wrong, "\n".join(wrong))

    def test_a_list_button_is_hidden_only_when_there_is_nothing_to_list(self):
        """A button with a counter says when it is hidden: at 0, not above it."""
        wrong = []
        for view, node, _models in self._all_nodes():
            condition = (node.get("invisible") or "").strip()
            if node.tag == "button" and re.fullmatch(
                r"\w+_count\s*(>=?\s*\d+|!=\s*0)|\w+_count", condition
            ):
                wrong.append(f"{view.xml_id}: {node.get('name')} {condition}")
        self.assertFalse(wrong, "\n".join(wrong))

# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""Two reports about one controller at the same moment lose nothing.

Two real transactions, as two workers have them: what one has not seen of the
other cannot be tested inside one transaction. The one that lost is run again
by Odoo from the start (odoo.service.model.retrying), as it is here.
"""

from psycopg2.errors import SerializationFailure

from odoo.sql_db import db_connect
from odoo.tests.common import TransactionCase, tagged
from odoo.tools import mute_logger

HARDWARE_INPUT = 1 << 4


@tagged("post_install", "-at_install", "rfid", "rfid_at_once")
class TestTwoThingsAboutAControllerAtOnce(TransactionCase):
    def setUp(self):
        super().setUp()
        env = self._a_transaction()
        module = env["hr.rfid.webstack"].create(
            {"name": "Two at once", "serial": "481310", "key": "7E7E"}
        )
        self.ctrl_id = (
            env["hr.rfid.ctrl"]
            .create(
                {
                    "name": "Two at once",
                    "ctrl_id": 7,
                    "webstack_id": module.id,
                    "hw_version": "31",
                    "sw_version": "752",
                    "mode": 2,
                    "inputs": 5,
                    "input_states": HARDWARE_INPUT,
                    "emergency_asked_from": 1,
                }
            )
            .id
        )
        env.cr.commit()
        env.cr.close()
        self.addCleanup(self._forget, module.id)

    def _a_transaction(self):
        cursor = db_connect(self.env.cr.dbname).cursor()
        self.addCleanup(cursor.close)
        return self.env(cr=cursor)

    def _forget(self, module_id):
        env = self._a_transaction()
        module = env["hr.rfid.webstack"].browse(module_id)
        env["hr.rfid.command"].search([("webstack_id", "=", module_id)]).unlink()
        env["hr.rfid.event.system"].search([("webstack_id", "=", module_id)]).unlink()
        module.controllers.unlink()
        module.unlink()
        env.cr.commit()

    def _ctrl(self, env):
        ctrl = env["hr.rfid.ctrl"].browse(self.ctrl_id)
        self.assertTrue(ctrl.input_states is not None)  # it has seen the database
        return ctrl

    def test_a_new_question_is_not_closed_by_the_answer_to_the_old_one(self):
        """The alarm starts again while the answer "it has ended" is handled."""
        report, answer = self._a_transaction(), self._a_transaction()
        self.addCleanup(answer.cr.rollback)
        old = report["hr.rfid.command"].create(
            {
                "webstack_id": self._ctrl(report).webstack_id.id,
                "controller_id": self.ctrl_id,
                "cmd": "B3",
                "status": "Process",
            }
        )
        report.cr.commit()
        reported, answered = self._ctrl(report), self._ctrl(answer)

        reported._ask_whether_the_emergency_lasts()
        report.cr.commit()

        def settle():
            answered.input_states = 0
            answered._settle_the_emergency(answer["hr.rfid.command"].browse(old.id))
            answer.flush_all()

        with self.assertRaises(SerializationFailure), mute_logger("odoo.sql_db"):
            settle()
        answer.cr.rollback()
        answer.invalidate_all()
        settle()
        answer.cr.commit()

        report.invalidate_all()
        self.assertGreater(reported.emergency_asked_from, old.id, "still to be told")

    def test_a_card_taken_while_a_portion_is_written_does_not_come_back(self):
        """The portion was read before the card was taken away; written after
        it, it would give the card its door again."""
        portion, person = self._a_transaction(), self._a_transaction()
        self.addCleanup(person.cr.rollback)
        self._ctrl(portion).cards_rewrite = "writing"
        portion.cr.commit()
        written, changed = self._ctrl(portion), self._ctrl(person)

        def take():
            person["hr.rfid.command"].add_remove_card(
                "0012340055", changed.id, "0000", "00000000", 0, 1, False
            )
            person.flush_all()

        portion["hr.rfid.command"].add_remove_card(
            "0012340055", written.id, "0000", "00000000", 1, 1, False
        )
        portion.flush_all()
        portion.cr.commit()
        with self.assertRaises(SerializationFailure), mute_logger("odoo.sql_db"):
            take()
        person.cr.rollback()
        person.invalidate_all()
        take()
        person.cr.commit()

        self.assertEqual(self._rights_waiting(person), ["0"])

    def _rights_waiting(self, env):
        return (
            env["hr.rfid.command"]
            .search(
                [("controller_id", "=", self.ctrl_id), ("cmd", "=", "D1")], order="id"
            )
            .mapped("rights_data")
        )

    # ------------------------------------------------------------------
    # The last portion: nothing is left to renew after it
    # ------------------------------------------------------------------
    def _a_card_to_write(self):
        """One person with one card and one door; the old cards are erased."""
        env = self._a_transaction()
        group = env["hr.rfid.access.group"].create({"name": "At once"})
        department = env["hr.department"].create(
            {"name": "At once", "hr_rfid_allowed_access_groups": [(4, group.id)]}
        )
        employee = env["hr.employee"].create(
            {"name": "At once", "department_id": department.id}
        )
        door = env["hr.rfid.door"].create(
            {"name": "At once", "number": 1, "controller_id": self.ctrl_id}
        )
        group.add_doors(door)
        group._flush()
        employee.add_acc_gr(group)
        card = env["hr.rfid.card"].create(
            {
                "number": "0012340056",
                "card_input_type": "w34",
                "employee_id": employee.id,
            }
        )
        self.assertEqual(card.door_rel_ids.door_id, door)
        env["hr.rfid.command"].search([("controller_id", "=", self.ctrl_id)]).unlink()
        self._ctrl(env).cards_rewrite = "writing"
        env.cr.commit()
        made = [
            (records._name, records.ids)
            for records in (card, employee, department, group)
        ]
        env.cr.close()
        self.addCleanup(self._forget_the_person, made)
        return card.id

    def _forget_the_person(self, made):
        env = self._a_transaction()
        for model, ids in made:
            env[model].with_context(active_test=False).browse(ids).unlink()
        env.cr.commit()

    def _run_again(self, env, work):
        """The one that lost is undone and run from the start, as Odoo does."""
        with self.assertRaises(SerializationFailure), mute_logger("odoo.sql_db"):
            work()
        env.cr.rollback()
        env.invalidate_all()
        work()
        env.cr.commit()

    def _both_begin(self, card_id):
        portion, person = self._a_transaction(), self._a_transaction()
        self.addCleanup(portion.cr.rollback)
        self.addCleanup(person.cr.rollback)
        written, card = self._ctrl(portion), person["hr.rfid.card"].browse(card_id)
        self.assertEqual(self._ctrl(person).cards_rewrite, "writing")

        def write_the_portion():
            if written.cards_rewrite == "writing":
                written._write_a_portion_of_cards()
            portion.flush_all()

        def stop_the_card():
            card.active = False
            person.flush_all()

        return portion, write_the_portion, person, stop_the_card

    def test_a_card_stopped_beside_the_last_portion_opens_nothing(self):
        """The portion is saved first: the stopping is run again after it."""
        card_id = self._a_card_to_write()
        portion, write_the_portion, person, stop_the_card = self._both_begin(card_id)

        write_the_portion()
        self.assertFalse(self._ctrl(portion).cards_rewrite, "it was the last one")
        self.assertEqual(self._rights_waiting(portion), ["1"])
        portion.cr.commit()
        self._run_again(person, stop_the_card)

        self.assertEqual(self._rights_waiting(person)[-1:], ["0"])

    def test_a_card_stopped_first_is_not_written_by_the_last_portion(self):
        card_id = self._a_card_to_write()
        portion, write_the_portion, person, stop_the_card = self._both_begin(card_id)

        stop_the_card()
        person.cr.commit()
        self._run_again(portion, write_the_portion)

        self.assertEqual(self._rights_waiting(portion), ["0"])
        self.assertFalse(self._ctrl(portion).cards_rewrite)

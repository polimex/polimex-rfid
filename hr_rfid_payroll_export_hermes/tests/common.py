"""A door with an entry and an exit reader, the people who pass it, an export.

The days are Sofia days: Sofia is two hours ahead of UTC in November, so a
pass shortly after midnight there is the day before in UTC - the shape every
test of "the person's own day" has to build. The clock stands still at noon
in Sofia on 11 November 2026 (10:00 UTC); with two days back, the file holds
9, 10 and 11 November.

The export mechanism lives in hr_rfid_payroll_export, which has no payroll
system of its own; the HeRMeS layout of this module is the one installed, so
the mechanism is tested here.
"""

import base64
import hashlib
import shutil
import sys
import tempfile
import types
from datetime import date, timedelta
from unittest.mock import patch

from odoo.tests import TransactionCase, freeze_time

from odoo.addons.hr_attendance_multi_rfid.tests.common import in_sofia, one_door
from odoo.addons.hr_rfid_payroll_export.tests.common import set_passes_aside

NOON_IN_SOFIA = "2026-11-11 10:00:00"
FIRST_DAY = date(2026, 11, 9)
SECOND_DAY = date(2026, 11, 10)
TODAY = date(2026, 11, 11)
HERMES_FILE = "IMP_PA_CHECKINS.TXT"
SFTP_PASSWORD = "secret"
RUN_LOGGER = "odoo.addons.hr_rfid_payroll_export.models.hr_rfid_payroll_export_run"
EXPORT_LOGGER = "odoo.addons.hr_rfid_payroll_export.models.hr_rfid_payroll_export"
# sha256(b"server-key-one") in base64 without padding, as ssh-keygen -lf prints it.
FIRST_KEY_FINGERPRINT = "ssh-ed25519 SHA256:eMk9XKlQb4Pj2/iL5uRcsraQgjg8fAobPO14bx84SoI"


def at(day, hour, minute=0, second=0):
    """The moment a Sofia wall clock shows on that day, as naive UTC."""
    return in_sofia(day, hour, minute) + timedelta(seconds=second)


def fingerprint(blob, name="ssh-ed25519"):
    """A key as ``ssh-keygen -lf`` prints it: SHA256 in base64, no padding."""
    digest = base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")
    return f"{name} SHA256:{digest}"


class FakeKey:
    """What paramiko gives a host key policy: a key with a type and bytes."""

    def __init__(self, blob, name="ssh-ed25519"):
        self.blob = blob
        self.name = name

    def get_name(self):
        return self.name

    def asbytes(self):
        return self.blob


class FakeSSHException(Exception):
    """paramiko.SSHException: what paramiko raises for a failure of SSH itself."""


class FakeAuthenticationException(FakeSSHException):
    """paramiko.AuthenticationException, a kind of SSHException as in paramiko."""


class FakeSftpServer:
    """An SFTP server as far as a delivery sees it: files, a key, a log.

    The delivery imports paramiko when it sends: ``serve()`` puts a stand-in
    module in its place, so the tests run (and say what they prove) on a server
    without the library as well; nothing here imports the real one.

    ``posix_rename``: whether the server has the OpenSSH extension; without it
    paramiko raises IOError with no errno (sftp_client._convert_status); an
    OSError instance is raised as it is (a refusal with an errno, or a timeout).
    ``fail_upload``: an exception the upload raises, after part of the file was
    written.
    ``fail_rename_of_upload``: a plain rename of the uploaded temporary file
    fails (the old file, moved aside, can still be moved back).
    ``fail_put_back``: moving the old file (``.old``) back to its name fails too.
    ``fail_remove``: an exception every removal of a file raises.
    ``fail_connect``: an exception the connection raises (after the key check).
    ``connections``: how many times a connection was opened.
    ``user``: the user of the last login that worked.
    ``files``, ``calls``: what is on the server, and every call in order.
    """

    def __init__(self, key=b"server-key-one", posix_rename=True):
        self.key = FakeKey(key)
        self.password = SFTP_PASSWORD
        self.files = {}
        self.calls = []
        self.posix_rename = posix_rename
        self.fail_upload = None
        self.fail_rename_of_upload = False
        self.fail_connect = None
        self.fail_put_back = False
        self.fail_remove = None
        self.connections = 0
        self.user = None

    def client(self):
        return FakeSshClient(self)

    def serve(self):
        """While open, ``import paramiko`` gives a module whose client is this server's."""
        paramiko = types.ModuleType("paramiko")
        paramiko.SSHClient = self.client
        paramiko.SSHException = FakeSSHException
        paramiko.AuthenticationException = FakeAuthenticationException
        return patch.dict(sys.modules, {"paramiko": paramiko})


class FakeSshClient:
    """paramiko.SSHClient: asks the policy about the key, then opens SFTP."""

    def __init__(self, server):
        self.server = server
        self.policy = None

    def set_missing_host_key_policy(self, policy):
        self.policy = policy

    def connect(self, hostname, **kwargs):
        self.server.connections += 1
        self.server.calls.append(("connect", hostname, kwargs["port"]))
        # No known_hosts is loaded: paramiko asks the policy every time.
        self.policy.missing_host_key(self, hostname, self.server.key)
        if self.server.fail_connect:
            raise self.server.fail_connect
        # Only the export's own password logs in: no keys of the Odoo server's
        # user, no SSH agent.
        if (
            kwargs.get("password") != self.server.password
            or kwargs.get("look_for_keys") is not False
            or kwargs.get("allow_agent") is not False
        ):
            raise FakeAuthenticationException("Authentication failed.")
        self.server.calls.append(("login", kwargs["username"]))
        self.server.user = kwargs["username"]

    def open_sftp(self):
        return FakeSftp(self.server)

    def close(self):
        self.server.calls.append(("close",))


class FakeChannel:
    def settimeout(self, seconds):
        pass


class FakeSftp:
    def __init__(self, server):
        self.server = server

    def get_channel(self):
        return FakeChannel()

    def listdir(self, path):
        self.server.calls.append(("listdir", path))
        return sorted(self.server.files)

    def normalize(self, path):
        """The folder as the server names it: '.' is the user's home folder."""
        return f"/home/{self.server.user}" if path == "." else path

    def putfo(self, handle, path):
        self.server.calls.append(("putfo", path))
        if self.server.fail_upload:
            # The disk filled up half way: part of the file is on the server.
            self.server.files[path] = handle.read()[:5]
            raise self.server.fail_upload
        self.server.files[path] = handle.read()

    def posix_rename(self, old, new):
        self.server.calls.append(("posix_rename", old, new))
        if isinstance(self.server.posix_rename, OSError):
            raise self.server.posix_rename
        if not self.server.posix_rename:
            raise OSError("Operation unsupported")
        self.server.files[new] = self.server.files.pop(old)

    def remove(self, path):
        self.server.calls.append(("remove", path))
        if self.server.fail_remove:
            raise self.server.fail_remove
        if path not in self.server.files:
            raise FileNotFoundError(2, "No such file")
        del self.server.files[path]

    def rename(self, old, new):
        """A plain SFTP rename: refused onto an existing file (like the servers
        without posix-rename), "no such file" when there is nothing to move."""
        self.server.calls.append(("rename", old, new))
        if old not in self.server.files:
            raise FileNotFoundError(2, "No such file")
        if (
            new in self.server.files
            or (self.server.fail_rename_of_upload and old.endswith(".tmp"))
            or (self.server.fail_put_back and old.endswith(".old"))
        ):
            raise OSError("Failure")
        self.server.files[new] = self.server.files.pop(old)

    def close(self):
        pass


class PeopleAtADoor:
    """Two people of the company with cards, and a door with an in and an out reader."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        set_passes_aside(cls.env)
        cls.company = cls.env.company
        # The company's days, and so "today" of the export, are Sofia days.
        cls.company.resource_calendar_id.tz = "Europe/Sofia"
        cls.door, cls.reader_in, cls.reader_out = one_door(cls.env, "Payroll", 4321, 7)
        Employee = cls.env["hr.employee"]
        cls.ivan = Employee.create(
            {"name": "Ivan Workman", "identification_id": "1001", "tz": "Europe/Sofia"}
        )
        cls.maria = Employee.create(
            {"name": "Maria Shift", "identification_id": "1002", "tz": "Europe/Sofia"}
        )
        cls.ivan_card = cls._card(cls.ivan, "0000071001")
        cls.maria_card = cls._card(cls.maria, "0000071002")

    @classmethod
    def _card(cls, employee, number):
        return (
            cls.env["hr.rfid.card"]
            .with_context(no_hardware_commands=True)
            .create(
                {
                    "number": number,
                    "employee_id": employee.id,
                    "company_id": employee.company_id.id,
                }
            )
        )

    def another_company_with_a_door(self):
        """A second company of the database, with a door on a module of its own.

        :return: (company, door, reader_in, reader_out)
        """
        company = self.env["res.company"].create({"name": "Branch employer"})
        company.resource_calendar_id.tz = "Europe/Sofia"
        door, reader_in, reader_out = one_door(
            self.env["res.company"].with_company(company).env, "Branch", 4322, 8
        )
        return company, door, reader_in, reader_out

    def pass_door(
        self, employee, reader, moment, action="1", card=None, door=None, workcode=None
    ):
        """Somebody shows a card at a reader; action '1' = let through.

        Made with the action, card and work code at once (not a granted pass
        changed after): the attendance of the set is built when it is created.
        """
        return self.env["hr.rfid.event.user"].create(
            {
                "employee_id": employee.id,
                "door_id": (door or self.door).id,
                "reader_id": reader.id,
                "card_id": card.id if card else False,
                "event_time": moment,
                "event_action": action,
                "workcode_id": workcode.id if workcode else False,
            }
        )

    def make_profile(self, **values):
        return self.env["hr.rfid.payroll.export"].create(
            {
                "name": "HeRMeS - head office",
                "target": "hermes",
                "hermes_org_code": "ORG01",
                "employee_identifier": "identification_id",
                "days_back": 2,
                "delivery": "download",
                **values,
            }
        )

    def make_folder(self):
        folder = tempfile.mkdtemp(prefix="payroll_export_test_")
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        return folder

    @staticmethod
    def file_of(run):
        """The bytes of the run's file, as it was made."""
        return base64.b64decode(run.with_context(bin_size=False).file or b"")

    @staticmethod
    def lines_of(run):
        content = PeopleAtADoor.file_of(run).decode("ascii")
        return content.split("\r\n")[:-1] if content else []


@freeze_time(NOON_IN_SOFIA)
class PayrollExportCase(PeopleAtADoor, TransactionCase):
    """The clock stands at noon in Sofia on 11 November 2026."""

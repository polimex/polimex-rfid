# Introduction
This module extends the RFID Access Control (hr_rfid) module, allowing it to import user data from Cloud based Access Control System by Polimex

https://my.polimex.online

https://schoolsafety.online

# Features
* Import all Users and cards.
* Import All Access Control Groups.
* Import all Access Users Rights.

Controllers, modules and user events are not imported.

People of a customer who are in no department there get a department with the name
of the customer. An employee with no department at all comes with the cards but
without access. After every import a message says how many people were imported
and how many came without access.

# Configuration

Nothing has to be set up after the module is installed: everything the import
asks for is chosen in its own windows, each time it is run.

- In the first window: the cloud, the access token, and whether people come as
  employees or as contacts.
- In the second window: the department for employees who have none in the old
  cloud, and the company for contacts.

# Usage

1. Switch on the developer mode (the menu is shown only there).
2. As an administrator of the access control, open RFID System > Hardware
   Manager > Old Cloud Import.
3. Choose the cloud, paste the access token from your account there and press
   "Check Connection & continue".
4. Tick the people to import and press "Start Full Import".

The access token is used for this import only. It is cleaned from Odoo together
with the window, about an hour after it was typed; after that the import asks
for it again.

When the old cloud cannot be read, the window says what to check. The exact
reason is in the log of the server, without the access token.

# Running the import again

The import can be run as often as you like. Everything it creates is marked
with the cloud record it came from, so a later run finds that work instead of
doing it a second time:

- Somebody already imported is not offered in the list again; the window says how
  many there are. With "List people already imported" ticked in the first window
  they are listed too, and importing them gives them the cards and access groups
  they have in the old cloud and not in Odoo. That includes a card deleted or
  access taken away in Odoo while the old cloud still has it, so take it away
  there as well. Somebody archived in Odoo is not offered.
- A customer, a department, a person or a card that is already here is used as
  it is - no second copy is made.
- An access group somebody already has is not given to them again.
- A card entered in Odoo by hand is recognised by its number when the same person
  has it. When somebody else has the number, or the card is archived, it is left
  out and the message names it. The other cards still come.
- Access through a group that is not in Odoo yet is left out, and the message says
  for how many people. Import the access groups and then these people again.

The two clouds are kept apart, so the same record number on
my.polimex.online and on schoolsafety.online is never taken for the same
person. Nothing is deleted, and nothing already corrected here is overwritten.

**One thing to check first.** Databases filled by a version of this import from
before August 2026 were marked in a different way, which the current version
does not read. On such a database the people imported back then are offered
again and would come in as new records. If you are not sure which case you are
in, import one person first and see whether a second copy appears before doing
the rest.

# Requirements

* No

```console

```


* PIP envirement

```code

```

* Token from old account

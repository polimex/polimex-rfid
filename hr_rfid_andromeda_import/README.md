# Introduction
This module extends the RFID Access Control (hr_rfid) module, allowing it to import user data from Windows based Andromeda Access Control System by Polimex

# Features
* Import all Users and cards.
* Import All Access Control Groups.
* Import all Access Users Rights.

# Configuration

Nothing is set up in Odoo after installing. What the import needs is outside
Odoo, on the server that runs it:

1. The Firebird client library and the Python package `fdb` (see Requirements
   below).
2. The Windows computer with Andromeda must be reachable from the Odoo server on
   the Firebird port (3050).

# Usage

1. Switch on the developer mode (the menu is shown only there).
2. As an administrator of the access control, open RFID System > Hardware Manager > Andromeda Import.
3. Type the IP address of the Andromeda computer, the path of its database
   file and the user name and password of that database, choose what to import (people, access groups) and whether people come in
   as employees or as contacts, then press "Check Connection & continue".
4. In the next window choose the department or company for people that have none
   in Andromeda, tick the people to import (or "Select all") and press
   "Start Full Import". A message says how many were imported.

People of a company who are in no department there get a department with the name
of the company. An employee with no department at all comes with the cards but
without access, and the message says how many there are.

The password is used for this import only. It is cleaned from Odoo together with
the window, about an hour after it was typed; after that the import asks for it
again.

# Running the import again

The import can be run as often as you like. Everything it creates is marked
with the Andromeda record it came from, so a later run finds that work instead
of doing it a second time:

- Somebody already imported is not offered in the list again; the window says how
  many there are. With "List people already imported" ticked in the first window
  they are listed too, and importing them gives them the cards and access groups
  they have in Andromeda and not in Odoo. That includes a card deleted or access
  taken away in Odoo while Andromeda still has it, so take it away there as well.
  Somebody archived in Odoo is not offered.
- A company, a department, a person or a card that is already here is used as
  it is - no second copy is made.
- An access group somebody already has is not given to them again.
- A card that was switched off in Andromeda is not handed out again as a
  working one. When its number works for another person there, only the working
  card comes, and the message does not mention the other.
- A card entered in Odoo by hand is recognised by its number when the same person
  has it. When somebody else has the number, or the card is archived, it is left
  out and the message names it. The other cards still come.
- Access through a group that is not in Odoo yet is left out, and the message says
  for how many people. Import the access groups and then these people again.

Nothing is deleted and nothing already corrected here is overwritten: a name
you have put right in Odoo stays as you left it.

**One thing to check first.** Databases filled by a version of this import from
before August 2026 were marked in a different way, which the current version
does not read. On such a database the people imported back then are offered
again and would come in as new records. If you are not sure which case you are
in, import one person first and see whether a second copy appears before doing
the rest.

# Requirements

* System packs

```console
sudo apt install libfbclient2
```


* PIP envirement

```code
pip install fdb
```

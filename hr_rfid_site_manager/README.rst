.. image:: https://img.shields.io/badge/licence-AGPL--3-blue.svg
   :target: http://www.gnu.org/licenses/agpl-3.0-standalone.html
   :alt: License: AGPL-3

====================
HR RFID Site Manager
====================

Groups access-control equipment into a tree of sites, so a building, a floor
and a room are records an operator can open, instead of a flat list of
webstacks, controllers and doors.

Configuration
-------------

No configuration is required. The module adds a Site Manager menu; create the
first site and attach webstacks, controllers or doors to it.

A site can create its own access group (the *Make access group* option), so
granting somebody the whole building is one assignment rather than one per
door.

The group of a site opens the doors of the site and of every site below it, and
follows the tree: when a floor is added, moved, archived or deleted, or a door is
put on it or taken off it, the groups of all the sites above change at once and
the controllers are told. Whoever makes such a change needs the right to manage
the access groups it touches; otherwise the change is refused. A group gets only
the doors its company may use: its own and those of a module shared with it.
When a module is shared, no longer shared or given to another company, the
groups follow. If somebody in the group would then hold a door through two
groups, the module is still shared; the history of the group says which doors
were left out and why.

The access group shows in *Made by site* which site it belongs to. Only that
group follows the doors, and switching the option off removes it. An access
group you made yourself and linked to the site is never changed and stays; when
the option is switched off, the history of the site names the groups that stay.
Deleting a site deletes every access group linked to it.

Updating from a version before 19.0.1.5.9
-----------------------------------------

Until that version every access group linked to a site with the option on
followed its doors and was removed with the option. The update keeps it so: all
of them are marked as made by the site. To keep one as a group of your own,
empty its *Site* field; with its next change the site makes itself a new group
if it has none left.

Earlier versions left some groups without doors of the sites below. The update
does not open these doors for anybody; it writes a warning in the server log for
every group that differs, with the numbers of the site, the group and the doors.
Until it is brought up to date, such a group gets the doors with the next change
of the site or of a site below it. The same change takes the extra doors in the
warning off the group; whoever is to keep them needs them in another group
first. To bring a group up to date at once, open Site Manager, make a
new empty site with the site in question as its *Parent site*, save, and delete
the empty site.

Usage
-----

Open RFID System > Hardware Manager > Site Manager. Each site shows what
is attached to it - webstacks, controllers, doors, access groups and alarm
line groups - with the counts of everything below it in the tree, and its
own state.

Sites nest: a child site's doors are counted on its parent as well, so the
top of the tree answers "how much equipment does this building hold".

The pages of the site form add what is already in the system and is at no site
yet: doors, controllers, modules, access groups and alarm line groups. An access
group taken off the site there is not deleted and stays with its people. The
group the site made itself cannot be taken off there: switch off *Make access
group* to delete it, or empty its *Site* to keep it as a group of your own.

A contact with sites is offered the access groups of those sites and of the
sites below them, and the groups that belong to no site. A contact without
sites is offered every group.

A site is found by any part of its full name, the path from the top of the
tree: typing "North Building" in a site field offers the building and every
site in it, and "North Building / Floor 2" offers that floor and its rooms,
not floor 2 of another building. The AI assistant finds sites the same way.

The alarm line groups of a site are armed and disarmed from its box in the
tree. The two buttons are shown to who has *View the door arm/disarm buttons*
in their user, and nobody else can send the command.

Contributors
------------

Polimex Holding Development team

Maintainer
----------

.. image:: https://raw.githubusercontent.com/polimex/logos/5c5af675ad5d6ef12bb29664c250196c51ac2bc8/company_logo.png
   :alt: Polimex Logo
   :target: https://polimex.co

This module is created and maintained by the Polimex Dev Team.

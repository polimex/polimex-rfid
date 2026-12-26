=========================
RFID System Portal plugin
=========================

Visitors, contacts and employees see their access cards and their passages in
the customer portal, and open a door with a QR code from the phone.

What it is for
==============

* A person with a barcode card opens the page of the card on the phone and holds
  the QR code in front of the reader at the door.
* The same page gives the card as a PDF badge to print.
* A person with a portal account sees a list of their own barcode cards and a
  list of their own passages.

What is set up after it is installed
====================================

Nothing is set up in this module: it is installed by itself when ``hr_rfid`` and
``portal`` are there. The access groups, the doors and the cards are the ones of
``hr_rfid``. For the lists in the portal the person needs portal access, given
from the contact with the standard action of Odoo. The page of one card opens
without an account, from its link.

How it is used
==============

1. Open the card of the person. ``Portal preview`` shows the page as the person
   sees it.
2. ``Share`` in the menu with the actions sends the link of the page by e-mail.
3. The person opens the link and holds the QR code in front of the reader.
4. With a portal account the cards are at ``/my/webcards`` and the passages at
   ``/my/events``.

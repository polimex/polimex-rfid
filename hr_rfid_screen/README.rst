============================================
RFID Messages on the Screen Next to a Door
============================================

A screen that a module drives stands next to a door. After a card this module
shows one message on it:

- why the card was refused: outside the allowed hours, already inside, another
  door is open; in any other case the person is sent to the reception;
- a note somebody wrote for this employee or contact;
- that the attendance was recorded, and when, or why it was not. This one is
  offered only when *RFID Attendance* is installed.

When there is more than one thing to say, the refusal goes first, then the
note, then the attendance. No message has the name of the person. A card under
duress brings nothing.

Setting up
==========

A screen appears by itself in *RFID System > Hardware Manager > Screens* when
its module reports it. A manager opens it and

1. chooses the readers it stands next to. Until then nothing is sent, and the
   page says so;
2. switches on the messages it shows. All are off at first. *Attendance Recorded*
   alone needs a reader of a door that counts attendance, and the page says when
   there is none;
3. sets for how many seconds a message stands, 3 to 60.

When the chosen readers are at more than one door, each message begins with the
name of its door.

Usage
=====

Notes
-----

An officer presses *Write a Note* on an employee or a contact, or *New* in
*RFID System > Card Management > Notes*. Everybody at the door can read a note.

A note comes out when the card of the person is accepted. One that did not stand
on the screen long enough, because another message took its place, waits for the
next passage. *Valid Until* is optional: after it the note does not come out.
Of several notes the oldest comes out first, one at each passage. One too long
for a screen does not hold back the others there. A note changed after it was sent
comes out again as it is now. The list of the notes says what keeps each of them
from the screen: no screen shows notes, the person has no active card, the text is
too long.

An officer who sees only their own department may write a note for anybody, and
sees the notes for their department and those they wrote.

What was shown
--------------

*RFID System > Events > Shown on the Screen* lists each message for 30 days: when,
on which screen, what it was about and whether it was shown. The text and the
person are not there.

The language is the one of the person, else the one of the company of the module.
A note is shown as it was written.

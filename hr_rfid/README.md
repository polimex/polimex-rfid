# Connecting with your Polimex Webstack after installing the RFID module 

1. Open the website of your webstack

TODO Implement this





# A module that is not accepted, or not ready yet

**A module that Odoo refuses is in the system events.** Its key is another one, or it is switched off (archived). The same refusal stays on one row, and the count says how many times it was repeated.

**After "Setup module for this odoo", and when a module is added, Odoo says what is left to do** in a message that stays until you close it: another device is on the serial port for controllers, or the module wants another password for the commands. Write the same password for users admin and sdk on the page of the module and in "Module Password" on its form in Odoo, then press "Read controllers". A module behind NAT does not need this password.

**A module that refuses the password is added, but not set up.** When you add it by hand, its form opens: write the password set on the page of the module in "Module Password", then press "Read controllers" and "Setup module for this odoo". Of modules found on the network the others are set up all the same, and the message names those that want a password and those that failed, with the reason. While "Behind NAT" is on, the form does not show the field for the password and the two buttons: switch it off first.

# A change waits for its module

A change made while a module is out of touch is not lost: a card taken away or a new schedule waits, however long, and goes to the controller when the module reports again. Until then the controller works with what it had. When the module is replaced with the wizard, the new one gets them. All other commands are removed after 14 days.

**Saving the IO table of an iCON180 leaves its alarm lines as they are.** In the rows "On Delay" and "Off Delay" only Out1 - Out4, the delays to leave and to enter, are saved: the controller keeps the state of its alarm lines in Out5 - Out8. Odoo reads the two rows first; if the controller does not answer, they are not changed, its system events say so and the table shows the old delays - save it again. On a hotel RF189 only this table says which alarm lines the controller watches, with Out8 of the row "On Delay": add 1 for line 1, 2 for line 2, 4 for line 3 and 8 for line 4 (5 = lines 1 and 3, 0 = none). Left as it was when the table was opened, the lines stay as they are. A change starts to work after the power of the controller is switched off and on again. The table shows it once the controller has taken it; if it does not, its system events say "The alarm lines were not switched" - set Out8 again and save.

**A door can be opened for up to 255 seconds.** Open / close doors refuses a longer time: the controllers cannot count more. On iCON50, iCON110 and iCON111 98 and 99 seconds are given as 97: these two numbers mean something else to them.

A command is "not sent again" when something newer was asked about the same card or setting (the card was taken away after it was given): the old command would bring the old state back. If the newer command has failed, send that one again.

# Turnstiles count only real passages

- A turnstile tells whether its arms really turned after it accepted a card. A card that was accepted while nobody went through is shown as "Card Granted (no entry)": it is not a passage, so it gives no attendance, moves nobody into or out of a zone and uses up no visit.
- **Reports the arms turned** on the form of the controller is ticked by itself the first time the turnstile reports a turn. Until then every accepted card counts as a passage, and once a day the system events say that this turnstile does not report its arms - check the wiring of the limit switch of the arms.
- When you replace the turnstile or its limit switch broke, untick **Reports the arms turned**: every accepted card counts as a passage again until the next real turn ticks it.

# Inputs: Normally Open or Normally Closed

The controller's form, page **Setup**, lists its inputs with a switch
**Mask (NC/NO)** each:

- **Checked** (as from the factory): the input is active when its contact
  closes - for a normally open (NO) button or sensor.
- **Unchecked**: the input is active when its contact opens or when nothing is
  connected - for a normally closed (NC) one.

One of the inputs is for the fire panel. Unchecked, with nothing connected to
it, the doors open and stay open; the form warns when it is set so (iCON115 and
iCON130 with firmware 7.46 or newer, the turnstile and iCON180 with 7.47 or
newer).

All inputs are written together, so nothing is sent before the controller has
said how they are set. A change made earlier waits for its answer, and the form
says so.

# Connecting with your Polimex Webstack after installing the RFID module 

1. Open the website of your webstack

TODO Implement this






# A module that is not accepted, or not ready yet

**A module that Odoo refuses is in the system events.** Its key is another one, or it is switched off (archived). The same refusal stays on one row, and the count says how many times it was repeated.

**After "Setup module for this odoo", and when a module is added, Odoo says what is left to do** in a message that stays until you close it: the module did not say its settings, another device is on the serial port for controllers, or the module wants another password for the commands. For the password, write the same one for users admin and sdk on the page of the module and in "Module Password" on its form in Odoo, then press "Read controllers". A module behind NAT does not need this password.

**A module that refuses the password is added, but not set up.** When you add it by hand, its form opens: write the password set on the page of the module in "Module Password", then press "Read controllers" and "Setup module for this odoo". Of modules found on the network the others are set up all the same, and the message names those that want a password, and those that did not answer with the reason: do the same on the form of each.

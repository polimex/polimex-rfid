# Connecting with your Polimex Webstack after installing the RFID module 

1. Open the website of your webstack

TODO Implement this





# Turnstiles count only real passages

- A turnstile tells whether its arms really turned after it accepted a card. A card that was accepted while nobody went through is shown as "Card Granted (no entry)": it is not a passage, so it gives no attendance, moves nobody into or out of a zone and uses up no visit.
- **Reports the arms turned** on the form of the controller is ticked by itself the first time the turnstile reports a turn. Until then every accepted card counts as a passage, and once a day the system events say that this turnstile does not report its arms - check the wiring of the limit switch of the arms.
- When you replace the turnstile or its limit switch broke, untick **Reports the arms turned**: every accepted card counts as a passage again until the next real turn ticks it.
